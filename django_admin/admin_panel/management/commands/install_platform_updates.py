from contextlib import nullcontext

from django.core.management.base import BaseCommand
from django.db import connection, transaction

from admin_panel.models import (
    AssistantConversation, AssistantMessage, AttendanceRecord, ChatMessage, ChatParticipant, ChatRoom,
    ControlWorkScore, DiscountRegulation, GeekCoinMonthAllowance, GeekCoinTransaction, Hackathon,
    HackathonSubmission, HackathonTeam, HelpRequest, Lesson, LessonCompletion, LessonQuiz, MentorAccount,
    Notification, QuizAttempt, QuizQuestion, ReferralReward, ScheduleSession, ScoreAdjustment, ShopProduct,
    SkillStatusOverride, StaffGroupAssignment, StandUpScore, StudentDocument, StudentFeedback, Submission,
    Task, TaskDeadlineExtension, TutorDailyQuota, User,
)


NEW_TABLES = (
    TutorDailyQuota, LessonCompletion, SkillStatusOverride, Hackathon, HackathonTeam, HackathonSubmission,
    StaffGroupAssignment, GeekCoinMonthAllowance, MentorAccount, ScheduleSession, HelpRequest,
    GeekCoinTransaction, AttendanceRecord, StandUpScore, ControlWorkScore, DiscountRegulation,
    AssistantConversation, AssistantMessage, Notification, ChatRoom, ChatParticipant, ChatMessage,
    LessonQuiz, QuizQuestion, QuizAttempt, StudentDocument, ReferralReward, StudentFeedback,
)


POSTGRES_ALTER_STATEMENTS = (
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "is_public_portfolio" boolean NOT NULL DEFAULT false',
    'ALTER TABLE "User" ALTER COLUMN "is_public_portfolio" SET DEFAULT true',
    "ALTER TABLE \"Lesson\" ADD COLUMN IF NOT EXISTS \"lesson_summary\" text NOT NULL DEFAULT ''",
    "ALTER TABLE \"Lesson\" ADD COLUMN IF NOT EXISTS \"skill_branch\" varchar(128) NOT NULL DEFAULT 'Основной трек'",
    "ALTER TABLE \"Lesson\" ADD COLUMN IF NOT EXISTS \"skill_badge\" varchar(64) NOT NULL DEFAULT ''",
    'ALTER TABLE "Lesson" ADD COLUMN IF NOT EXISTS "force_unlocked" boolean NOT NULL DEFAULT false',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "is_active" boolean NOT NULL DEFAULT true',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "streak_freezes" integer NOT NULL DEFAULT 0',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "deadline_boosters" integer NOT NULL DEFAULT 0',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "active_avatar_frame" varchar(64) NULL',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "unlocked_avatar_frames" jsonb NOT NULL DEFAULT \'[]\'::jsonb',
    'ALTER TABLE "ScoreAdjustment" ADD COLUMN IF NOT EXISTS "counts_toward_score" boolean NOT NULL DEFAULT true',
    'ALTER TABLE "Task" ADD COLUMN IF NOT EXISTS "deadline" timestamptz NULL',
    'ALTER TABLE "Submission" ADD COLUMN IF NOT EXISTS "ai_feedback" text NULL',
    'ALTER TABLE "Submission" ADD COLUMN IF NOT EXISTS "ai_reviewed_at" timestamptz NULL',
    'ALTER TABLE "ShopProduct" ADD COLUMN IF NOT EXISTS "item_type" varchar(32) NOT NULL DEFAULT \'PHYSICAL\'',
    'ALTER TABLE "ShopProduct" ADD COLUMN IF NOT EXISTS "metadata" jsonb NOT NULL DEFAULT \'{}\'::jsonb',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "senior_mentor_id" varchar(64) NULL REFERENCES "User" ("id") ON DELETE SET NULL',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "assigned_roles" jsonb NOT NULL DEFAULT \'[]\'::jsonb',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "active_role" varchar(32) NULL',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "referral_code" varchar(32) NULL',
    'ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "referred_by_id" varchar(64) NULL REFERENCES "User" ("id") ON DELETE SET NULL',
    'CREATE UNIQUE INDEX IF NOT EXISTS "idx_user_referral_code_uniq" ON "User" ("referral_code") WHERE "referral_code" IS NOT NULL',
    'CREATE INDEX IF NOT EXISTS "idx_user_senior_mentor_id" ON "User" ("senior_mentor_id")',
    '''CREATE TABLE IF NOT EXISTS "TaskDeadlineExtension" (
        "id" varchar(64) PRIMARY KEY,
        "user_id" varchar(64) NOT NULL REFERENCES "User" ("id") ON DELETE CASCADE,
        "task_id" varchar(64) NOT NULL REFERENCES "Task" ("id") ON DELETE CASCADE,
        "extended_until" timestamptz NOT NULL,
        "created_at" timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CONSTRAINT "task_deadline_ext_user_task_uniq" UNIQUE ("user_id", "task_id")
    )''',
    'CREATE INDEX IF NOT EXISTS "idx_user_role_active" ON "User" ("role", "is_active")',
    'CREATE INDEX IF NOT EXISTS "idx_submission_user_created" ON "Submission" ("user_id", "created_at" DESC)',
    'CREATE INDEX IF NOT EXISTS "idx_deadline_ext_task_id" ON "TaskDeadlineExtension" ("task_id")',
)

MODEL_NEW_FIELDS = (
    (User, ('is_active', 'streak_freezes', 'deadline_boosters', 'active_avatar_frame', 'unlocked_avatar_frames',
            'senior_mentor', 'assigned_roles', 'active_role', 'referral_code', 'referred_by')),
    (Lesson, ('lesson_summary', 'skill_branch', 'skill_badge', 'force_unlocked')),
    (Task, ('deadline',)),
    (Submission, ('ai_feedback', 'ai_reviewed_at')),
    (ScoreAdjustment, ('counts_toward_score',)),
    (ShopProduct, ('item_type', 'metadata')),
)


class Command(BaseCommand):
    help = 'Idempotently install v2 platform columns and tables on PostgreSQL and SQLite.'

    def handle(self, *args, **options):
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM pg_type WHERE typname = 'Role'")
                if cursor.fetchone():
                    for val in ('OWNER', 'CURATOR', 'SENIOR_MENTOR', 'MENTOR'):
                        cursor.execute(f"ALTER TYPE \"Role\" ADD VALUE IF NOT EXISTS '{val}'")
        with (transaction.atomic() if connection.vendor == 'postgresql' else nullcontext()):
            if connection.vendor == 'postgresql':
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(hashtext('merts.install_platform_updates'))")
                    existing_tables = set(connection.introspection.table_names(cursor))
                with connection.schema_editor(atomic=False) as editor:
                    for model in (User, Lesson, Task, Submission, ShopProduct, ScoreAdjustment, *NEW_TABLES):
                        if model._meta.db_table not in existing_tables:
                            editor.create_model(model)
                            existing_tables.add(model._meta.db_table)
                with connection.cursor() as cursor:
                    for sql in POSTGRES_ALTER_STATEMENTS:
                        cursor.execute(sql)
            else:
                with connection.schema_editor(atomic=True) as editor:
                    tables = set(connection.introspection.table_names())
                    for model, field_names in MODEL_NEW_FIELDS:
                        table = model._meta.db_table
                        if table not in tables:
                            editor.create_model(model)
                            tables.add(table)
                            continue
                        with connection.cursor() as cursor:
                            cols = {c.name for c in connection.introspection.get_table_description(cursor, table)}
                        if model is User and 'is_public_portfolio' not in cols:
                            field = User._meta.get_field('is_public_portfolio').clone()
                            field.set_attributes_from_name('is_public_portfolio')
                            field.model = User
                            field.db_default = False
                            editor.add_field(User, field)
                        for field_name in field_names:
                            field = model._meta.get_field(field_name)
                            if field.column not in cols:
                                editor.add_field(model, field)
                    for model in (TaskDeadlineExtension, *NEW_TABLES):
                        if model._meta.db_table not in tables:
                            editor.create_model(model)
        from admin_panel.services.tabel_service import ensure_default_discount_regulations
        ensure_default_discount_regulations()
        self.stdout.write(self.style.SUCCESS('Platform update schema installed idempotently.'))
