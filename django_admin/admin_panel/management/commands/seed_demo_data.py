from datetime import datetime, time, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from admin_panel.management.commands.install_shop import CATALOG
from admin_panel.management.demo_curriculum import CURRICULUM
from admin_panel.models import (
    Achievement, Lesson, RoleChoices, ShopItemTypeChoices, ShopOrder, ShopOrderStatus,
    ShopProduct, StudyGroup, Submission, SubmissionStatusChoices, Task, User, UserAchievement,
)
from admin_panel.services.shop_service import shop_balance


COURSE_TZ = ZoneInfo('Asia/Bishkek')
GROUPS = ('demo-01', 'lab-01')
STUDENTS = (
    ('Мира Жумабекова', 2, 12, 'gold'),
    ('Данияр Токтоматов', 1, 8, 'neon'),
    ('София Ким', 1, 5, ''),
    ('Алибек Осмонов', 2, 3, 'cyber'),
    ('Лейла Исакова', 1, 2, ''),
    ('Тимур Сарыбаев', 2, 1, 'flame'),
    ('Амелия Нарбаева', 2, 9, 'flame'),
    ('Арсен Шерматов', 1, 7, ''),
    ('Айдана Усубалиева', 2, 6, 'gold'),
    ('Марк Касымов', 1, 4, ''),
    ('Жанара Эшалиева', 1, 0, 'neon'),
    ('Эмир Нурматов', 2, 3, ''),
)
PHYSICAL_STOCK = (3, 3, 3, 3, 7, 7, 7, 7, 12, 12, 12, 0)


def demo_id(name):
    return str(uuid5(NAMESPACE_URL, f'mertsplatform:course-demo:v1:{name}'))


def create_missing(model, rows):
    existing = model.objects.in_bulk(row.pk for row in rows)
    missing = [row for row in rows if row.pk not in existing]
    if missing:
        # Bulk inserts bypass save signals, including all Telegram and AI queue producers.
        # Migrated PostgreSQL tables use native enums that reject Django's varchar[] UNNEST.
        batch_size = 1 if model in (User, Submission) else None
        model.objects.bulk_create(missing, batch_size=batch_size)
    return len(missing)


def seed_curriculum(today):
    lessons, tasks = [], []
    for month, (topic, module) in enumerate(CURRICULUM, 1):
        for order, (lesson, video_id, title, description, material, example, _) in enumerate(module, 1):
            lesson_date = today + timedelta(days=4 + 7 * ((month - 1) * 4 + order - 1))
            deadline = datetime.combine(lesson_date, time(23, 59), tzinfo=COURSE_TZ)
            lessons.append(Lesson(
                pk=demo_id(f'lesson:{month}:{order}'), title=lesson, order=order,
                month=month, group_number='ALL', video_link=f'https://www.youtube.com/watch?v={video_id}',
                youtube_id=video_id,
            ))
            tasks.append(Task(
                pk=demo_id(f'task:{month}:{order}'), title=title, description=description, topic=topic,
                month=month, order=order, group_number='ALL', example_link=example,
                attachment_link=material, deadline=deadline, max_score=100, is_bonus=order == 4,
            ))
    return create_missing(Lesson, lessons), create_missing(Task, tasks)


def seed_students(now):
    for name in GROUPS:
        group, _ = StudyGroup.objects.get_or_create(pk=demo_id(f'group:{name}'), defaults={'name': name})
        if group.name != name:
            raise CommandError(f'Demo group was renamed: {name}')

    students = [
        User(
            pk=demo_id(f'user:{index}'), login=f'merts-demo-{index:02d}',
            name=f'{name} · демо', password_hash=make_password(None), role=RoleChoices.STUDENT,
            group_number=GROUPS[(index - 1) // 6],
            study_group_id=demo_id(f'group:{GROUPS[(index - 1) // 6]}'),
            current_month=month, streak_count=streak, streak_freezes=index % 3,
            deadline_boosters=int(index % 3 == 1), active_avatar_frame=frame or None,
            unlocked_avatar_frames=[frame] if frame else [],
            last_active_date=now - timedelta(days=int(streak == 0)),
        )
        for index, (name, month, streak, frame) in enumerate(STUDENTS, 1)
    ]
    return students, create_missing(User, students)


def seed_submissions(students, now):
    submissions, awards = [], []
    catalog = {
        achievement.code: achievement.pk
        for achievement in Achievement.objects.filter(
            code__in=('WELCOME', 'FIRST_STEP', 'BONUS_HUNTER', 'BUG_HUNTER'), is_active=True,
        )
    }
    accepted, revision, in_review = (
        SubmissionStatusChoices.ACCEPTED, SubmissionStatusChoices.REVISION, SubmissionStatusChoices.IN_REVIEW,
    )
    for index, student in enumerate(students, 1):
        order = (index - 1) % 4 + 1
        month = student.current_month
        match index % 3:
            case 1:
                attempts = [(order, 1, accepted), (order % 4 + 1, 1, accepted)]
            case 2:
                attempts = [(order, 1, revision), (order, 2, accepted)]
            case _:
                attempts = [(order, 1, accepted), (order % 4 + 1, 1, in_review)]
        earned = {'WELCOME', 'FIRST_STEP'}
        for attempt_order, version, status in attempts:
            attempt_month = 1 if index == 1 and attempt_order == order else month
            _, _, _, _, _, example, feedback = CURRICULUM[attempt_month - 1][1][attempt_order - 1]
            submitted = now - timedelta(days=(index % 4) + 3 - version)
            reviewed = submitted + timedelta(hours=2)
            score = 69 + (index * 7 + attempt_order * 3) % 31 if status == accepted else None
            if status == accepted and attempt_order == 4:
                earned.add('BONUS_HUNTER')
            if status == accepted and version > 1:
                earned.add('BUG_HUNTER')
            reviews = {
                accepted: 'Критерии выполнены. Крайние случаи проверены, решение принято.',
                revision: f'Доработайте обработку граничного случая. {feedback}',
                in_review: '',
            }
            submissions.append(Submission(
                pk=demo_id(f'submission:{index}:{attempt_month}:{attempt_order}:{version}'),
                user_id=student.pk, task_id=demo_id(f'task:{attempt_month}:{attempt_order}'),
                status=status, version=version, score=score, was_revised=version > 1,
                solution_link=example,
                comment='Демонстрационная сдача. Ссылка ведёт на открытые учебные примеры MDN.',
                reviewer_comment=reviews[status],
                ai_feedback=f'Пример AI-разбора для демонстрации. {feedback}',
                ai_reviewed_at=reviewed, reviewed_at=reviewed if status != in_review else None,
                created_at=submitted, updated_at=reviewed,
            ))
        for code in sorted(earned & catalog.keys()):
            awards.append(UserAchievement(
                pk=demo_id(f'award:{index}:{code}'), user_id=student.pk, achievement_id=catalog[code],
            ))
    return create_missing(Submission, submissions), create_missing(UserAchievement, awards)


def seed_shop(student, now):
    order_ids = [demo_id(f'order:{status}') for status in (ShopOrderStatus.PENDING, ShopOrderStatus.COMPLETED)]
    existing = ShopOrder.objects.in_bulk(order_ids)
    if len(existing) == len(order_ids):
        return 0
    if existing:
        raise CommandError('The demo orders are incomplete. Review shop stock before re-seeding.')

    titles = [item[0] for item in CATALOG]
    products = ShopProduct.objects.select_for_update().filter(
        title__in=titles, item_type=ShopItemTypeChoices.PHYSICAL, is_active=True,
    ).in_bulk(field_name='title')
    if len(products) != len(titles):
        raise CommandError('The physical shop catalog is incomplete. Install or restore it before seeding.')
    product = products[titles[0]]
    if shop_balance(student)['availableCoins'] < 2 * product.price_coins:
        raise CommandError('The demo buyer has insufficient coins for the sample orders.')

    ShopOrder.objects.bulk_create([
        ShopOrder(
            pk=order_ids[0], user_id=student.pk, product=product, price_coins=product.price_coins,
            status=ShopOrderStatus.PENDING, comment='Демонстрационный заказ, выдача не требуется.',
        ),
        ShopOrder(
            pk=order_ids[1], user_id=student.pk, product=product, price_coins=product.price_coins,
            status=ShopOrderStatus.COMPLETED, comment='Демонстрационный заказ, выдача не требуется.',
            created_at=now - timedelta(days=2), processed_at=now - timedelta(days=1),
            processed_by='demo',
        ),
    ])
    for title, stock in zip(titles, PHYSICAL_STOCK, strict=True):
        products[title].stock = stock
    ShopProduct.objects.bulk_update(list(products.values()), ['stock'])
    return len(order_ids)


class Command(BaseCommand):
    help = 'Seed the two-month demo curriculum, students, submissions and sample orders.'

    @transaction.atomic
    def handle(self, *args, **options):
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(hashtext('merts.seed_demo_data'))")
        now = timezone.now()
        lessons, tasks = seed_curriculum(timezone.localdate(now, COURSE_TZ))
        students, users = seed_students(now)
        submissions, awards = seed_submissions(students, now)
        orders = seed_shop(students[0], now)
        self.stdout.write(
            f'Created: {lessons} lessons, {tasks} tasks, {users} students, '
            f'{submissions} submissions, {awards} awards, {orders} orders.'
        )
