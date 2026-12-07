import secrets
import uuid
from django.db import models, transaction
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator

chat_id_validator = RegexValidator(
    regex=r'^-?\d+$',
    message='Chat ID должен состоять только из цифр (с возможным знаком минус для групп/каналов).'
)


def generate_uuid() -> str:
    return str(uuid.uuid4())


class RoleChoices(models.TextChoices):
    STUDENT = 'STUDENT', 'Ученик (STUDENT)'
    MENTOR = 'MENTOR', 'Ментор (MENTOR)'
    SENIOR_MENTOR = 'SENIOR_MENTOR', 'Старший ментор (SENIOR_MENTOR)'
    CURATOR = 'CURATOR', 'Куратор (CURATOR)'
    OWNER = 'OWNER', 'Руководитель (OWNER)'
    ADMIN = 'ADMIN', 'Администратор (legacy OWNER)'


class SubmissionStatusChoices(models.TextChoices):
    SENT = 'SENT', 'Отправлено (SENT)'
    IN_REVIEW = 'IN_REVIEW', 'На проверке (IN_REVIEW)'
    REVISION = 'REVISION', 'На доработке (REVISION)'
    ACCEPTED = 'ACCEPTED', 'Принято (ACCEPTED)'


ALLOWED_SUBMISSION_TRANSITIONS = {
    SubmissionStatusChoices.SENT: {
        SubmissionStatusChoices.SENT,
        SubmissionStatusChoices.IN_REVIEW,
        SubmissionStatusChoices.REVISION,
        SubmissionStatusChoices.ACCEPTED,
    },
    SubmissionStatusChoices.IN_REVIEW: {
        SubmissionStatusChoices.IN_REVIEW,
        SubmissionStatusChoices.REVISION,
        SubmissionStatusChoices.ACCEPTED,
    },
    SubmissionStatusChoices.REVISION: {
        SubmissionStatusChoices.REVISION,
        SubmissionStatusChoices.IN_REVIEW,
        SubmissionStatusChoices.ACCEPTED,
    },
    SubmissionStatusChoices.ACCEPTED: {
        SubmissionStatusChoices.ACCEPTED,
        SubmissionStatusChoices.REVISION,
    },
}


class TriggerTypeChoices(models.TextChoices):
    MANUAL = 'MANUAL', 'Ручная выдача (MANUAL)'
    ON_REGISTER = 'ON_REGISTER', 'При регистрации / первом входе (ON_REGISTER)'
    TOTAL_SCORE = 'TOTAL_SCORE', 'Набрать X суммарных баллов (TOTAL_SCORE)'
    ACCEPTED_TASKS = 'ACCEPTED_TASKS', 'Сдать X принятых заданий (ACCEPTED_TASKS)'
    BONUS_TASKS = 'BONUS_TASKS', 'Сдать X бонусных заданий (BONUS_TASKS)'
    FIRST_TRY_ACCEPTED = 'FIRST_TRY_ACCEPTED', 'Сдать X заданий с 1-й попытки (FIRST_TRY_ACCEPTED)'
    PERFECT_SCORE = 'PERFECT_SCORE', 'Сдать X заданий на макс. балл (PERFECT_SCORE)'
    REVISION_ACCEPTED = 'REVISION_ACCEPTED', 'Сдать X заданий после доработки (REVISION_ACCEPTED)'
    STREAK_DAYS = 'STREAK_DAYS', 'Активность X дней подряд / стрик (STREAK_DAYS)'
    EASTER_EGG = 'EASTER_EGG', 'Секретная пасхалка (EASTER_EGG)'


class AchievementCategoryChoices(models.TextChoices):
    START = 'START', 'Старт (START)'
    TASKS = 'TASKS', 'Домашки (TASKS)'
    SCORES = 'SCORES', 'Баллы (SCORES)'
    SECRET = 'SECRET', 'Секретные (SECRET)'
    SPECIAL = 'SPECIAL', 'Особые (SPECIAL)'
    STREAK = 'STREAK', 'Стрик (STREAK)'
    GENERAL = 'general', 'Общие (general)'


class AtomicModel(models.Model):
    class Meta:
        abstract = True

    @transaction.atomic
    def save(self, *args, **kwargs):
        return super().save(*args, **kwargs)


class User(AtomicModel):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    login = models.CharField('Логин', max_length=255, unique=True)
    password_hash = models.CharField('Хэш пароля', max_length=255)
    role = models.CharField('Роль', max_length=32, choices=RoleChoices.choices, default=RoleChoices.STUDENT)
    has_subscription = models.BooleanField(default=True, db_default=True)
    subscription_expires_at = models.DateTimeField(null=True, blank=True)
    must_change_password = models.BooleanField(default=False, db_default=False)
    password_uses_sha256 = models.BooleanField(default=False, db_default=False)
    name = models.CharField('Имя', max_length=255, blank=True, null=True)
    telegram = models.CharField('Telegram', max_length=255, blank=True, null=True)
    telegram_chat_id = models.CharField(
        'Telegram Chat ID',
        max_length=255,
        unique=True,
        blank=True,
        null=True,
        validators=[chat_id_validator],
        help_text='Числовой Chat ID ментора в Telegram для получения карточек сдачи ДЗ',
    )
    telegram_auth_code = models.CharField('Telegram код привязки', max_length=255, unique=True, blank=True, null=True)
    telegram_username = models.CharField('Telegram Username', max_length=255, blank=True, null=True)
    group_number = models.CharField('Номер группы', max_length=64, blank=True, null=True)
    study_group = models.ForeignKey(
        'StudyGroup',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column='group_id',
        related_name='students',
        verbose_name='Учебная группа',
    )
    current_month = models.IntegerField('Текущий месяц', default=1)
    is_public_portfolio = models.BooleanField('Публичное портфолио', default=True, db_default=True)
    avatar_url = models.TextField('URL аватара', blank=True, null=True)
    banner_url = models.TextField('URL баннера', blank=True, null=True)
    streak_count = models.IntegerField('Стрик (дней)', default=0)
    streak_freezes = models.IntegerField('Заморозки стрика', default=0, db_default=0)
    deadline_boosters = models.IntegerField('Бустеры дедлайна (+24ч)', default=0, db_default=0)
    active_avatar_frame = models.CharField('Активная рамка аватара', max_length=64, blank=True, null=True)
    unlocked_avatar_frames = models.JSONField('Разблокированные рамки', default=list, blank=True)
    is_active = models.BooleanField('Активен', default=True, db_default=True)
    last_active_date = models.DateTimeField('Последняя активность', blank=True, null=True)
    mentor = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='students',
        db_column='mentor_id',
        limit_choices_to={'role__in': [RoleChoices.ADMIN, RoleChoices.OWNER, RoleChoices.CURATOR, RoleChoices.SENIOR_MENTOR, RoleChoices.MENTOR]},
        verbose_name='Персональный ментор',
    )
    senior_mentor = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='subordinate_mentors',
        db_column='senior_mentor_id',
        limit_choices_to={'role__in': [RoleChoices.SENIOR_MENTOR, RoleChoices.CURATOR, RoleChoices.OWNER, RoleChoices.ADMIN]},
        verbose_name='Старший ментор',
    )
    assigned_roles = models.JSONField('Назначенные роли', default=list, blank=True)
    active_role = models.CharField('Активная роль в интерфейсе', max_length=32, blank=True, null=True)
    referral_code = models.CharField('Реферальный код', max_length=32, unique=True, blank=True, null=True)
    referred_by = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='referrals',
        db_column='referred_by_id',
        verbose_name='Пригласил',
    )
    created_at = models.DateTimeField('Дата создания', default=timezone.now)
    updated_at = models.DateTimeField('Дата обновления', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'User'
        verbose_name = 'Пользователь'
        verbose_name_plural = 'Пользователи'
        ordering = ['-created_at']

    USERNAME_FIELD = 'login'
    REQUIRED_FIELDS = []

    @property
    def is_authenticated(self):
        return True

    @property
    def is_anonymous(self):
        return False

    @property
    def is_staff(self):
        return self.role in (RoleChoices.ADMIN, RoleChoices.OWNER, RoleChoices.CURATOR)

    @property
    def is_superuser(self):
        return self.role in (RoleChoices.ADMIN, RoleChoices.OWNER)

    def check_password(self, raw_password: str) -> bool:
        from django.contrib.auth.hashers import check_password
        import bcrypt, hashlib
        if not raw_password or len(raw_password) > 1024:
            return False
        if not self.password_hash.startswith(('$2a$', '$2b$', '$2y$')):
            return check_password(raw_password, self.password_hash)
        # Existing accounts include bcrypt(raw) and bcrypt(SHA256(raw)).
        try:
            raw_bytes = raw_password.encode('utf-8')
            candidates = [hashlib.sha256(raw_bytes).hexdigest().encode('ascii')]
            if not self.password_uses_sha256 and len(raw_bytes) <= 72:
                candidates.insert(0, raw_bytes)
            return any(bcrypt.checkpw(candidate, self.password_hash.encode('utf-8')) for candidate in candidates)
        except (ValueError, UnicodeEncodeError):
            return False

    def set_password(self, raw_password: str) -> None:
        from django.contrib.auth.hashers import make_password
        self.password_hash = make_password(raw_password)
        self.password_uses_sha256 = False

    def calculate_total_score(self) -> int:
        from django.db.models import Sum
        from admin_panel.services.score_service import latest_accepted
        sub_score = latest_accepted(self.submissions.all()).aggregate(s=Sum('score'))['s'] or 0
        adj_score = self.score_adjustments.filter(counts_toward_score=True).aggregate(s=Sum('amount'))['s'] or 0
        return sub_score + adj_score

    def accepted_tasks_count(self) -> int:
        from admin_panel.services.score_service import latest_accepted
        return latest_accepted(self.submissions.all()).count()

    def save(self, *args, **kwargs):
        self.updated_at = timezone.now()
        self.telegram_chat_id = (self.telegram_chat_id or '').strip() or None
        study_group = None
        if self.study_group_id:
            try:
                study_group = self.study_group
            except StudyGroup.DoesNotExist:
                self.study_group_id = None
        if study_group:
            self.group_number = study_group.name
        elif self.group_number:
            self.group_number = self.group_number.strip()
            matched = StudyGroup.objects.filter(name__iexact=self.group_number).first()
            self.study_group = matched
            if matched:
                self.group_number = matched.name
        if self.group_number and (not self.current_month or self.current_month == 1):
            from admin_panel.services.group_service import parse_month_from_group_name
            extracted = parse_month_from_group_name(self.group_number)
            if extracted > 1:
                self.current_month = extracted
        if not self.referral_code:
            self.referral_code = f'MP-{secrets.token_hex(4).upper()}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name or self.login} (@{self.login})"


class Session(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='sessions',
        db_column='user_id',
        verbose_name='Пользователь',
    )
    refresh_token = models.CharField('Refresh Token', max_length=512, unique=True, db_column='refresh_token')
    expires_at = models.DateTimeField('Срок действия', db_column='expires_at')
    created_at = models.DateTimeField('Дата создания', default=timezone.now, db_column='created_at')

    class Meta:
        managed = False
        db_table = 'Session'
        verbose_name = 'Сессия пользователя'
        verbose_name_plural = 'Сессии пользователей'
        ordering = ['-created_at']

    def __str__(self):
        return f"Session for {self.user.login} ({self.id})"


class StudyGroup(models.Model):
    def clean(self):
        super().clean()
        if self.is_active:
            from admin_panel.services.group_service import validate_group_name
            self.name = validate_group_name(self.name)

    is_active = models.BooleanField(default=True, db_default=True)
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    name = models.CharField('Название группы', max_length=64, unique=True)
    month = models.IntegerField('Месяц обучения', default=1)
    created_at = models.DateTimeField('Дата создания', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'StudyGroup'
        verbose_name = 'Учебная группа'
        verbose_name_plural = 'Учебные группы'
        ordering = ['month', 'name']

    def __str__(self):
        return f"{self.name} (Месяц {self.month})"

    def save(self, *args, **kwargs):
        if not self.month or self.month == 1:
            from admin_panel.services.group_service import parse_month_from_group_name
            self.month = parse_month_from_group_name(self.name)
        super().save(*args, **kwargs)

    @property
    def students_count(self) -> int:
        return User.objects.filter(role=RoleChoices.STUDENT, group_number=self.name).count()

    @property
    def lessons_count(self) -> int:
        return Lesson.objects.filter(group_number=self.name).count()

    @property
    def tasks_count(self) -> int:
        return Task.objects.filter(group_number=self.name).count()


class Lesson(AtomicModel):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    title = models.CharField('Название урока', max_length=255)
    lesson_summary = models.TextField('Конспект и ключевые тезисы урока', blank=True, default='', db_default='')
    skill_branch = models.CharField('Ветка навыков', max_length=128, default='Основной трек', db_default='Основной трек')
    skill_badge = models.CharField('Значок навыка', max_length=64, blank=True, default='', db_default='')
    force_unlocked = models.BooleanField('Принудительно открыть узел', default=False, db_default=False)
    video_link = models.CharField('Ссылка на видео', max_length=500)
    youtube_id = models.CharField('YouTube ID', max_length=128, blank=True)
    group_number = models.CharField('Номер группы', max_length=64, default='1')
    month = models.IntegerField('Месяц', default=1)
    order = models.IntegerField('Порядок', default=1)
    created_at = models.DateTimeField('Дата создания', default=timezone.now)
    updated_at = models.DateTimeField('Дата обновления', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'Lesson'
        verbose_name = 'Видеоурок'
        verbose_name_plural = 'Видеоуроки'
        ordering = ['group_number', 'month', 'order']

    def save(self, *args, **kwargs):
        self.updated_at = timezone.now()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[Группа {self.group_number} | Месяц {self.month} | #{self.order}] {self.title}"


class LessonCompletion(models.Model):
    user = models.ForeignKey(User, models.CASCADE)
    lesson = models.ForeignKey(Lesson, models.CASCADE)

    class Meta:
        managed = False
        db_table = 'LessonCompletion'
        constraints = [models.UniqueConstraint(fields=('user', 'lesson'), name='lesson_completion_unique')]


class SkillStatus(models.TextChoices):
    COMPLETED = 'COMPLETED', 'Пройдено'
    ACTIVE = 'ACTIVE', 'Текущий'
    LOCKED = 'LOCKED', 'Закрыто'


class SkillStatusOverride(models.Model):
    user = models.ForeignKey(User, models.CASCADE)
    lesson = models.ForeignKey(Lesson, models.CASCADE)
    status = models.CharField(max_length=9, choices=SkillStatus.choices)

    class Meta:
        managed = False
        db_table = 'SkillStatusOverride'
        constraints = [models.UniqueConstraint(fields=('user', 'lesson'), name='skill_override_unique')]


class TutorDailyQuota(models.Model):
    user = models.OneToOneField(User, models.CASCADE, primary_key=True)
    day = models.DateField()
    used = models.PositiveSmallIntegerField(default=0)

    class Meta:
        managed = False
        db_table = 'TutorDailyQuota'


class Task(AtomicModel):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    title = models.CharField('Название задания', max_length=255)
    description = models.TextField('Описание задания')
    topic = models.CharField('Тема (стек)', max_length=128)
    group_number = models.CharField(
        'Целевая группа',
        max_length=64,
        blank=True,
        null=True,
        help_text='Оставьте пустым (или укажите ALL) для всех групп месяца или выберите конкретную группу',
    )
    month = models.IntegerField('Месяц', default=1)
    order = models.IntegerField('Порядок', default=1)
    example_link = models.CharField('Ссылка на пример', max_length=500, blank=True, null=True)
    attachment_link = models.CharField('Ссылка на материалы', max_length=500, blank=True, null=True)
    has_score = models.BooleanField('Оценивается баллами', default=True)
    max_score = models.IntegerField('Макс. балл', blank=True, null=True)
    is_bonus = models.BooleanField('Бонусное задание', default=False)
    deadline = models.DateTimeField('Дедлайн сдачи', blank=True, null=True)
    created_at = models.DateTimeField('Дата создания', default=timezone.now)
    updated_at = models.DateTimeField('Дата обновления', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'Task'
        verbose_name = 'Задание'
        verbose_name_plural = 'Учебные задания'
        ordering = ['month', 'order']

    def save(self, *args, **kwargs):
        if self.has_score and self.max_score is None:
            from admin_panel.services.settings_service import get_setting
            base_points = int(get_setting('default_task_points', 10) or 10)
            multiplier = int(get_setting('bonus_task_multiplier', 2) or 2) if self.is_bonus else 1
            self.max_score = base_points * max(1, multiplier)
        self.updated_at = timezone.now()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[Месяц {self.month}] {self.title} ({self.topic})"


class TaskDeadlineExtension(AtomicModel):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(
        User,
        models.CASCADE,
        db_column='user_id',
        related_name='deadline_extensions',
        verbose_name='Студент',
    )
    task = models.ForeignKey(
        Task,
        models.CASCADE,
        db_column='task_id',
        related_name='deadline_extensions',
        verbose_name='Задание',
    )
    extended_until = models.DateTimeField('Продлено до')
    created_at = models.DateTimeField('Дата применения', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'TaskDeadlineExtension'
        unique_together = (('user', 'task'),)
        verbose_name = 'Продление дедлайна'
        verbose_name_plural = 'Продления дедлайнов'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user} -> {self.task} (до {self.extended_until})"


class Submission(AtomicModel):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, models.PROTECT, db_column='user_id', related_name='submissions', verbose_name='Студент')
    task = models.ForeignKey(Task, models.PROTECT, db_column='task_id', related_name='submissions', verbose_name='Задание')
    reviewer = models.ForeignKey(
        User,
        models.SET_NULL,
        db_column='reviewer_id',
        related_name='reviewed_submissions',
        blank=True,
        null=True,
        verbose_name='Проверяющий'
    )
    version = models.IntegerField('Попытка (версия)', default=1)
    comment = models.TextField('Комментарий студента', blank=True, null=True)
    solution_link = models.CharField('Ссылка на GitHub', max_length=500)
    status = models.CharField('Статус', max_length=32, choices=SubmissionStatusChoices.choices, default=SubmissionStatusChoices.SENT)
    was_revised = models.BooleanField('Была на доработке', default=False, db_default=False)
    score = models.IntegerField('Баллы', blank=True, null=True)
    reviewer_comment = models.TextField('Комментарий ревьюера', blank=True, null=True)
    mentor_telegram_msg_id = models.CharField('ID сообщения ментора в TG', max_length=255, blank=True, null=True)
    voice_feedback_url = models.CharField('Голосовой фидбек (file_id / URL)', max_length=500, blank=True, null=True)
    ai_feedback = models.TextField('AI-разбор кода', blank=True, null=True)
    ai_reviewed_at = models.DateTimeField('Дата AI-разбора', blank=True, null=True)
    reviewed_at = models.DateTimeField('Дата проверки', blank=True, null=True)
    created_at = models.DateTimeField('Дата отправки', default=timezone.now)
    updated_at = models.DateTimeField('Дата обновления', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'Submission'
        constraints = [models.UniqueConstraint(fields=['user', 'task', 'version'], name='submission_attempt_unique')]
        verbose_name = 'Сдача ДЗ'
        verbose_name_plural = 'Проверка ДЗ'
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        self.updated_at = timezone.now()
        if self.status == SubmissionStatusChoices.REVISION:
            self.was_revised = True
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user} — {self.task} (v{self.version}, {self.status})"


class HackathonStatus(models.TextChoices):
    UPCOMING = 'UPCOMING', 'Предстоящий'
    ACTIVE = 'ACTIVE', 'Идёт'
    JUDGING = 'JUDGING', 'На судействе'
    FINISHED = 'FINISHED', 'Завершён'


class Hackathon(AtomicModel):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    title = models.CharField('Название', max_length=255)
    description = models.TextField('Описание', blank=True)
    case_brief = models.TextField('ТЗ кейса')
    allowed_groups = models.JSONField('Группы', default=list, blank=True,
                                      help_text='JSON-массив названий групп. Пустой массив открывает хакатон всем.')
    starts_at = models.DateTimeField('Начало')
    ends_at = models.DateTimeField('Дедлайн')
    prize_1_coins = models.PositiveIntegerField('Монеты за 1 место', default=0)
    prize_2_coins = models.PositiveIntegerField('Монеты за 2 место', default=0)
    prize_3_coins = models.PositiveIntegerField('Монеты за 3 место', default=0)
    status = models.CharField('Статус', max_length=16, choices=HackathonStatus.choices, default=HackathonStatus.UPCOMING)

    class Meta:
        managed = False
        db_table = 'Hackathon'
        ordering = ['-starts_at', 'id']
        verbose_name = 'Хакатон'
        verbose_name_plural = 'Хакатоны'
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F('starts_at')), name='hackathon_valid_period')]

    def clean(self):
        super().clean()
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({'ends_at': 'Дедлайн должен быть позже начала.'})
        if not isinstance(self.allowed_groups, list) or any(
            not isinstance(group, str) or not group.strip() or len(group) > 64 for group in self.allowed_groups
        ):
            raise ValidationError({'allowed_groups': 'Укажите JSON-массив названий групп, например ["js-01"].'})

    def status_at(self, now):
        if self.status == HackathonStatus.FINISHED:
            return HackathonStatus.FINISHED
        if self.status == HackathonStatus.JUDGING or now >= self.ends_at:
            return HackathonStatus.JUDGING
        return HackathonStatus.UPCOMING if now < self.starts_at else HackathonStatus.ACTIVE

    def __str__(self):
        return self.title


class HackathonTeam(AtomicModel):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    hackathon = models.ForeignKey(Hackathon, models.PROTECT, related_name='teams', verbose_name='Хакатон')
    name = models.CharField('Название команды', max_length=100)
    captain = models.ForeignKey(User, models.PROTECT, related_name='captained_hackathon_teams', verbose_name='Капитан')
    members = models.ManyToManyField(User, related_name='hackathon_teams', verbose_name='Участники')

    class Meta:
        managed = False
        db_table = 'HackathonTeam'
        ordering = ['name', 'id']
        verbose_name = 'Команда хакатона'
        verbose_name_plural = 'Команды хакатонов'

    def __str__(self):
        return self.name


class HackathonSubmission(AtomicModel):
    team = models.OneToOneField(HackathonTeam, models.PROTECT, related_name='solution', verbose_name='Команда')
    github_url = models.URLField('GitHub', max_length=500)
    deploy_url = models.URLField('Деплой', max_length=500)
    pitch_note = models.TextField('Описание решения', blank=True)
    mentor_score = models.PositiveSmallIntegerField('Оценка', null=True, blank=True, validators=[MaxValueValidator(100)])
    mentor_comment = models.TextField('Комментарий ментора', blank=True)
    place = models.PositiveSmallIntegerField('Место', null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(3)])
    submitted_at = models.DateTimeField('Время отправки решения', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'HackathonSubmission'
        ordering = ['submitted_at', 'id']
        verbose_name = 'Работа хакатона'
        verbose_name_plural = 'Работы хакатонов'
        constraints = [
            models.CheckConstraint(condition=models.Q(mentor_score__isnull=True) | models.Q(mentor_score__range=(0, 100)),
                                   name='hackathon_mentor_score_range'),
            models.CheckConstraint(condition=models.Q(place__isnull=True) | models.Q(place__range=(1, 3)),
                                   name='hackathon_place_range'),
        ]

    def __str__(self):
        return str(self.team)


class ScoreAdjustment(AtomicModel):
    idempotency_key = models.CharField(max_length=128, unique=True, null=True, blank=True)
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, models.PROTECT, db_column='user_id', related_name='score_adjustments', verbose_name='Студент')
    admin = models.ForeignKey(User, models.PROTECT, db_column='admin_id', related_name='given_adjustments', verbose_name='Администратор')
    amount = models.IntegerField('Изменение баллов (+/-)')
    counts_toward_score = models.BooleanField('Учитывается в рейтинге', default=True, db_default=True, editable=False)
    reason = models.TextField('Причина')
    month = models.IntegerField('Месяц', default=1)
    created_at = models.DateTimeField('Дата начисления', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'ScoreAdjustment'
        verbose_name = 'Корректировка баллов'
        verbose_name_plural = 'Бонусы и штрафы'
        ordering = ['-created_at']

    def __str__(self):
        sign = '+' if self.amount >= 0 else ''
        unit = "баллов" if self.counts_toward_score else "монет"
        return f"{self.user}: {sign}{self.amount} {unit} ({self.reason})"


class Achievement(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    code = models.CharField('Код ачивки', max_length=128, unique=True)
    title = models.CharField('Название', max_length=255)
    description = models.TextField('Описание')
    icon_url = models.TextField(
        'Иконка (URL / Data URI)',
        default='/api/v1/media/presets/icons/trophy.svg',
    )
    category = models.CharField(
        'Категория',
        max_length=128,
        choices=AchievementCategoryChoices.choices,
        default=AchievementCategoryChoices.TASKS,
    )
    trigger_type = models.CharField(
        'Тип триггера (правило)',
        max_length=64,
        choices=TriggerTypeChoices.choices,
        default=TriggerTypeChoices.MANUAL,
    )
    threshold = models.IntegerField(
        'Порог срабатывания (X)',
        blank=True,
        null=True,
        help_text='Числовое значение для триггеров баллов и заданий (например: 100 для баллов или 5 для ДЗ). Для MANUAL / ON_REGISTER / EASTER_EGG оставьте пустым.',
    )
    points = models.IntegerField('Очки за ачивку (+pts)', default=10)
    criteria = models.TextField('Критерий получения (текст для студента)', blank=True, null=True)
    is_active = models.BooleanField('Активна', default=True)
    created_at = models.DateTimeField('Дата создания', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'Achievement'
        verbose_name = 'Достижение (Ачивка)'
        verbose_name_plural = 'Каталог ачивок'
        ordering = ['created_at']

    def __str__(self):
        return f"{self.title} ({self.code})"


class UserAchievement(AtomicModel):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, models.PROTECT, db_column='user_id', related_name='user_achievements', verbose_name='Студент')
    achievement = models.ForeignKey(Achievement, models.PROTECT, db_column='achievement_id', related_name='user_achievements', verbose_name='Достижение')
    awarded_at = models.DateTimeField('Дата награждения', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'UserAchievement'
        unique_together = (('user', 'achievement'),)
        verbose_name = 'Выданная ачивка'
        verbose_name_plural = 'Выданные ачивки'
        ordering = ['-awarded_at']

    def __str__(self):
        return f"{self.user} -> {self.achievement}"


class MonthlyScoreArchive(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, models.PROTECT, db_column='user_id', related_name='monthly_archives', verbose_name='Студент')
    month = models.IntegerField('Месяц')
    final_score = models.IntegerField('Итоговый балл')
    tasks_accepted_count = models.IntegerField('Принято задач')
    final_rank = models.IntegerField('Итоговое место')
    archived_at = models.DateTimeField('Дата архивации', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'MonthlyScoreArchive'
        unique_together = (('user', 'month'),)
        verbose_name = 'Архив рейтинга месяца'
        verbose_name_plural = 'Архивы рейтинга по месяцам'
        ordering = ['-month', 'final_rank']

    def __str__(self):
        return f"Месяц {self.month} | #{self.final_rank} {self.user} ({self.final_score} pts)"


class MediaAsset(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    kind = models.CharField('Тип медиа (AVATAR / BANNER / ICON)', max_length=64, default='GENERAL')
    mime_type = models.CharField('MIME-тип', max_length=128)
    data = models.BinaryField('Бинарные данные (WebP / SVG)')
    size_bytes = models.IntegerField('Размер (байт)')
    owner_id = models.CharField('ID владельца (User ID)', max_length=64, blank=True, null=True)
    created_at = models.DateTimeField('Дата загрузки', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'MediaAsset'
        verbose_name = 'Медиа-ассет (PostgreSQL)'
        verbose_name_plural = 'Медиа-ассеты (PostgreSQL)'
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.kind}] {self.id} ({self.mime_type}, {self.size_bytes} bytes)"


class SubscriptionGrant(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    telegram_username = models.CharField(max_length=32, unique=True)
    telegram_user_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    user = models.OneToOneField(User, on_delete=models.PROTECT, null=True, blank=True)
    group = models.ForeignKey(StudyGroup, on_delete=models.PROTECT)
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    granted_by = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'SubscriptionGrant'
        verbose_name = 'Доступ к платформе'
        verbose_name_plural = 'Доступ к платформе'

    def __str__(self):
        return '@' + self.telegram_username


class TelegramIdentity(models.Model):
    telegram_user_id = models.CharField(primary_key=True, max_length=64)
    username = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'TelegramIdentity'


class PasswordResetTicket(models.Model):
    token_hash = models.CharField(primary_key=True, max_length=64)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    expires_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'PasswordResetTicket'


class AuthRateBucket(models.Model):
    key = models.CharField(primary_key=True, max_length=64)
    started_at = models.DateTimeField(default=timezone.now)
    attempts = models.IntegerField(default=0)
    class Meta:
        managed = False
        db_table = 'AuthRateBucket'


class TelegramUpdate(models.Model):
    update_id = models.BigIntegerField(primary_key=True)
    created_at = models.DateTimeField(default=timezone.now)
    class Meta:
        managed = False
        db_table = 'TelegramUpdate'


class TelegramOutbox(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid)
    dedupe_key = models.CharField(max_length=128, unique=True)
    chat_id = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=16, default='pending', db_index=True)
    attempts = models.IntegerField(default=0)
    available_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    class Meta:
        managed = False
        db_table = 'TelegramOutbox'


class ShopItemTypeChoices(models.TextChoices):
    PHYSICAL = 'PHYSICAL', 'Физический товар (PHYSICAL)'
    STREAK_FREEZE = 'STREAK_FREEZE', 'Щит заморозки стрика (STREAK_FREEZE)'
    DEADLINE_EXTEND = 'DEADLINE_EXTEND', 'Купон продления дедлайна (DEADLINE_EXTEND)'
    AVATAR_FRAME = 'AVATAR_FRAME', 'Рамка аватара (AVATAR_FRAME)'


class ShopProduct(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    title = models.CharField('Название', max_length=255, unique=True)
    description = models.TextField('Описание', blank=True)
    price_som = models.PositiveIntegerField('Цена в сомах')
    price_coins = models.PositiveIntegerField('Цена в баллах')
    image_url = models.CharField('URL изображения', max_length=500, blank=True)
    stock = models.PositiveIntegerField('Остаток', default=0)
    is_active = models.BooleanField('Активен', default=True)
    order = models.PositiveIntegerField('Порядок', default=0)
    item_type = models.CharField(
        'Тип товара',
        max_length=32,
        choices=ShopItemTypeChoices.choices,
        default=ShopItemTypeChoices.PHYSICAL,
        db_default='PHYSICAL',
    )
    metadata = models.JSONField('Метаданные', default=dict, blank=True)

    class Meta:
        managed = False
        db_table = 'ShopProduct'
        verbose_name = 'Товар магазина мерча'
        verbose_name_plural = 'Магазин мерча (Товары)'
        ordering = ('order', 'title')

    def __str__(self):
        return self.title


class ShopOrderStatus(models.TextChoices):
    PENDING = 'PENDING', 'Ожидает'
    COMPLETED = 'COMPLETED', 'Выдан'
    CANCELLED = 'CANCELLED', 'Отменён'


class ShopOrder(models.Model):

    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, models.PROTECT, related_name='shop_orders', verbose_name='Студент')
    product = models.ForeignKey(ShopProduct, models.PROTECT, verbose_name='Товар')
    price_coins = models.PositiveIntegerField('Списано баллов')
    status = models.CharField('Статус', max_length=16, choices=ShopOrderStatus.choices, default=ShopOrderStatus.PENDING)
    comment = models.CharField('Комментарий', max_length=500, blank=True)
    created_at = models.DateTimeField('Дата заказа', default=timezone.now)
    processed_by = models.CharField('Обработал', max_length=150, blank=True)
    processed_at = models.DateTimeField('Дата обработки', null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'ShopOrder'
        verbose_name = 'Заказ мерча'
        verbose_name_plural = 'Заказы мерча'
        ordering = ('-created_at', '-id')
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=ShopOrderStatus.values),
                                   name='shop_order_valid_status'),
        ]


class SettingTypeChoices(models.TextChoices):
    STRING = 'string', 'Строка (string)'
    INT = 'int', 'Целое число (int)'
    BOOL = 'bool', 'Флаг true/false (bool)'
    JSON = 'json', 'JSON'
    TEXT = 'text', 'Многострочный текст (text)'


class SettingCategoryChoices(models.TextChoices):
    BRANDING = 'branding', 'Брендинг и ссылки'
    GAMIFICATION = 'gamification', 'Геймификация и обучение'
    ACCESS = 'access', 'Регистрация и доступы'
    TELEGRAM = 'telegram', 'Telegram и шаблоны'


class PlatformSetting(models.Model):
    key = models.CharField('Ключ', max_length=100, unique=True, db_index=True)
    value = models.TextField('Значение', blank=True, default='')
    value_type = models.CharField(
        'Тип',
        max_length=16,
        choices=SettingTypeChoices.choices,
        default=SettingTypeChoices.STRING,
    )
    category = models.CharField(
        'Категория',
        max_length=32,
        choices=SettingCategoryChoices.choices,
        default=SettingCategoryChoices.BRANDING,
    )
    description = models.CharField('Описание', max_length=500, blank=True, default='')
    is_public = models.BooleanField('Публичная (отдаётся в API)', default=False)
    updated_at = models.DateTimeField('Обновлено', auto_now=True)

    class Meta:
        managed = True
        db_table = 'PlatformSetting'
        verbose_name = 'Настройка платформы'
        verbose_name_plural = 'Настройки платформы'
        ordering = ('category', 'key')

    def clean(self):
        from admin_panel.services.settings_service import validate_setting_value
        self.key = (self.key or '').strip()
        self.value = validate_setting_value(self.key, self.value, self.value_type, is_public=self.is_public)

    def __str__(self):
        return f"{self.key} = {self.value[:60]}"


class AuthVignette(PlatformSetting):
    class Meta:
        proxy = True
        verbose_name = 'Виньетка входа / регистрации'
        verbose_name_plural = 'Виньетки (Вход / Регистрация)'


class AuthVignetteItem(models.Model):
    class Screen(models.TextChoices):
        REGISTER = 'REGISTER', 'Регистрация'
        LOGIN = 'LOGIN', 'Вход'
        BOTH = 'BOTH', 'Оба экрана'

    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    screen = models.CharField('Экран', max_length=8, choices=Screen.choices, default=Screen.REGISTER)
    # MediaAsset is bootstrapped separately from Django migrations.
    media_asset = models.ForeignKey(MediaAsset, on_delete=models.SET_NULL, null=True, blank=True, db_constraint=False)
    quote = models.TextField('Цитата', blank=True)
    is_active = models.BooleanField('Активна', default=True)

    class Meta:
        ordering = ('screen', 'id')
        verbose_name = 'Карточка виньетки'
        verbose_name_plural = 'Виньетки (Вход / Регистрация)'


# --- Geeks Wave 1 Port Models ---


class StaffGroupAssignment(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='group_assignments', db_column='user_id')
    group = models.ForeignKey(StudyGroup, on_delete=models.CASCADE, related_name='staff_assignments', db_column='group_id')
    role = models.CharField('Роль в группе', max_length=32, choices=RoleChoices.choices)
    created_at = models.DateTimeField('Дата назначения', default=timezone.now)

    class Meta:
        managed = False
        db_table = 'StaffGroupAssignment'
        constraints = [
            models.UniqueConstraint(fields=('user', 'group', 'role'), name='staff_group_assignment_unique'),
        ]
        verbose_name = 'Назначение сотрудника на группу'
        verbose_name_plural = 'Назначения сотрудников на группы'


class GeekCoinMonthAllowance(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='geekcoin_allowances', db_column='user_id')
    year_month = models.CharField('Месяц (YYYY-MM)', max_length=7)
    transfers_limit = models.PositiveSmallIntegerField('Лимит переводов', default=4)
    transfers_used = models.PositiveSmallIntegerField('Использовано переводов', default=0)
    nominal_amount = models.IntegerField('Номинал перевода', default=200)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'GeekCoinMonthAllowance'
        constraints = [
            models.UniqueConstraint(fields=('user', 'year_month'), name='geekcoin_allowance_user_ym_unique'),
        ]


class MentorAccount(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    mentor = models.OneToOneField(User, on_delete=models.CASCADE, related_name='mentor_account', db_column='mentor_id')
    qr_token = models.CharField('QR-токен ментора', max_length=64, unique=True)
    balance = models.IntegerField('Текущий баланс (GeekCoins)', default=0)
    total_earned = models.IntegerField('Всего начислено', default=0)
    total_paid_out = models.IntegerField('Всего выплачено', default=0)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'MentorAccount'
        verbose_name = 'Лицевой счёт ментора'
        verbose_name_plural = 'Лицевые счета менторов'


class GeekCoinTransactionType(models.TextChoices):
    TRANSFER_IN = 'TRANSFER_IN', 'Перевод от ученика (TRANSFER_IN)'
    BONUS = 'BONUS', 'Бонус (BONUS)'
    PAYOUT = 'PAYOUT', 'Выплата (PAYOUT)'


class ScheduleLessonType(models.TextChoices):
    OFFLINE = 'OFFLINE', 'Оффлайн'
    ONLINE = 'ONLINE', 'Онлайн'


class ScheduleSession(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    group = models.ForeignKey(StudyGroup, on_delete=models.CASCADE, related_name='schedule_sessions', db_column='group_id')
    lesson = models.ForeignKey(Lesson, on_delete=models.SET_NULL, null=True, blank=True, related_name='schedule_sessions', db_column='lesson_id')
    title = models.CharField('Название занятия', max_length=255)
    month = models.IntegerField('Месяц', default=1)
    lesson_number = models.IntegerField('Номер урока', default=1)
    starts_at = models.DateTimeField('Начало занятия')
    ends_at = models.DateTimeField('Окончание занятия', null=True, blank=True)
    room = models.CharField('Аудитория', max_length=64, blank=True, default='')
    floor = models.CharField('Этаж', max_length=32, blank=True, default='')
    lesson_type = models.CharField('Формат', max_length=16, choices=ScheduleLessonType.choices, default=ScheduleLessonType.OFFLINE)
    stream_url = models.CharField('Ссылка на стрим', max_length=500, blank=True, default='')
    qr_token = models.CharField('QR-токен посещаемости', max_length=64, unique=True)
    qr_expires_at = models.DateTimeField('Срок действия QR', null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_sessions', db_column='created_by_id')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'ScheduleSession'
        ordering = ['starts_at']


class HelpRequestStatus(models.TextChoices):
    OPEN = 'OPEN', 'Открыт'
    IN_PROGRESS = 'IN_PROGRESS', 'В работе'
    RESOLVED = 'RESOLVED', 'Решён'
    CANCELLED = 'CANCELLED', 'Отменён'


class HelpRequest(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='help_requests', db_column='student_id')
    mentor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_help_requests', db_column='mentor_id')
    group = models.ForeignKey(StudyGroup, on_delete=models.SET_NULL, null=True, blank=True, related_name='help_requests', db_column='group_id')
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name='help_requests', db_column='task_id')
    lesson = models.ForeignKey(Lesson, on_delete=models.SET_NULL, null=True, blank=True, related_name='help_requests', db_column='lesson_id')
    title = models.CharField('Тема вопроса', max_length=255)
    description = models.TextField('Описание проблемы', blank=True, default='')
    status = models.CharField('Статус', max_length=24, choices=HelpRequestStatus.choices, default=HelpRequestStatus.OPEN)
    reward_amount = models.IntegerField('Вознаграждение (GeekCoins)', default=200)
    geekcoin_tx_id = models.CharField('ID транзакции', max_length=64, blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'HelpRequest'
        ordering = ['-created_at']


class GeekCoinTransaction(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    tx_type = models.CharField('Тип операции', max_length=24, choices=GeekCoinTransactionType.choices)
    mentor_account = models.ForeignKey(MentorAccount, on_delete=models.CASCADE, related_name='transactions', db_column='mentor_account_id')
    from_user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='sent_geekcoin_transactions', db_column='from_user_id')
    performed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='performed_geekcoin_transactions', db_column='performed_by_id')
    help_request = models.ForeignKey(HelpRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name='geekcoin_transactions', db_column='help_request_id')
    amount = models.IntegerField('Сумма (GeekCoins)')
    year_month = models.CharField('Месяц (YYYY-MM)', max_length=7)
    idempotency_key = models.CharField(max_length=128, unique=True, null=True, blank=True)
    comment = models.TextField('Комментарий', blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'GeekCoinTransaction'
        ordering = ['-created_at']


class AttendanceStatus(models.TextChoices):
    OFFLINE = '1', 'Оффлайн (1)'
    ONLINE = 'ONLINE', 'Онлайн'
    ABSENT = '0', 'Пропуск (0)'


class AttendanceRecord(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='attendance_records', db_column='user_id')
    group = models.ForeignKey(StudyGroup, on_delete=models.SET_NULL, null=True, blank=True, related_name='attendance_records', db_column='group_id')
    lesson = models.ForeignKey(Lesson, on_delete=models.SET_NULL, null=True, blank=True, related_name='attendance_records', db_column='lesson_id')
    schedule_session = models.ForeignKey(ScheduleSession, on_delete=models.SET_NULL, null=True, blank=True, related_name='attendance_records', db_column='schedule_session_id')
    month = models.IntegerField('Месяц', default=1)
    lesson_number = models.IntegerField('Урок №', default=1)
    status = models.CharField('Статус', max_length=16, choices=AttendanceStatus.choices, default=AttendanceStatus.OFFLINE)
    marked_via_qr = models.BooleanField('Через QR', default=False)
    marked_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='marked_attendance_records', db_column='marked_by_id')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'AttendanceRecord'
        constraints = [
            models.UniqueConstraint(fields=('user', 'month', 'lesson_number'), name='attendance_user_month_lesson_unique'),
        ]


class StandUpScore(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='standup_scores', db_column='user_id')
    month = models.IntegerField('Месяц', default=1)
    score = models.IntegerField('Баллы StandUp', default=0)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='updated_standup_scores', db_column='updated_by_id')
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'StandUpScore'
        constraints = [
            models.UniqueConstraint(fields=('user', 'month'), name='standup_user_month_unique'),
        ]


class ControlWorkScore(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='control_work_scores', db_column='user_id')
    month = models.IntegerField('Месяц', default=1)
    work_number = models.PositiveSmallIntegerField('Контрольная №', default=1)
    score = models.IntegerField('Балл', default=0)
    comment = models.TextField('Комментарий', blank=True, default='')
    graded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='graded_control_works', db_column='graded_by_id')
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'ControlWorkScore'
        constraints = [
            models.UniqueConstraint(fields=('user', 'month', 'work_number'), name='control_work_user_month_num_unique'),
        ]


class DiscountRegulation(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    amount_som = models.IntegerField('Сумма скидки (сом)')
    min_hw_point = models.IntegerField('Мин. баллы за ДЗ')
    max_hw_point = models.IntegerField('Макс. баллы за ДЗ')
    min_test_point = models.IntegerField('Мин. баллы за контрольные')
    max_test_point = models.IntegerField('Макс. баллы за контрольные')
    min_attendance_count = models.IntegerField('Мин. кол-во посещений')
    is_active = models.BooleanField('Активно', default=True)
    order = models.IntegerField('Порядок', default=1)

    class Meta:
        managed = False
        db_table = 'DiscountRegulation'
        ordering = ['-amount_som', 'order']


class AssistantConversation(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='assistant_conversations', db_column='user_id')
    title = models.CharField('Заголовок', max_length=255, default='Новый диалог')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'AssistantConversation'
        ordering = ['-updated_at']


class AssistantMessage(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    conversation = models.ForeignKey(AssistantConversation, on_delete=models.CASCADE, related_name='messages', db_column='conversation_id')
    role = models.CharField(max_length=16)  # user | assistant
    content = models.TextField()
    sources = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'AssistantMessage'
        ordering = ['created_at']


class Notification(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications', db_column='user_id')
    kind = models.CharField(max_length=48, default='SYSTEM')
    title = models.CharField(max_length=255)
    body = models.TextField(blank=True, default='')
    payload = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'Notification'
        ordering = ['-created_at']


class ChatRoom(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    name = models.CharField(max_length=255)
    is_group = models.BooleanField(default=True)
    group = models.ForeignKey(StudyGroup, on_delete=models.SET_NULL, null=True, blank=True, related_name='chat_rooms', db_column='group_id')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'ChatRoom'
        ordering = ['-updated_at']


class ChatParticipant(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name='participants', db_column='room_id')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='chat_participations', db_column='user_id')
    last_read_at = models.DateTimeField(null=True, blank=True)
    joined_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'ChatParticipant'
        constraints = [
            models.UniqueConstraint(fields=('room', 'user'), name='chat_participant_room_user_unique'),
        ]


class ChatMessage(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    room = models.ForeignKey(ChatRoom, on_delete=models.CASCADE, related_name='messages', db_column='room_id')
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='chat_messages', db_column='sender_id')
    content = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'ChatMessage'
        ordering = ['created_at']


class LessonQuiz(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    lesson = models.OneToOneField(Lesson, on_delete=models.CASCADE, related_name='quiz', db_column='lesson_id')
    title = models.CharField(max_length=255)
    passing_score = models.IntegerField(default=70)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'LessonQuiz'


class QuizQuestion(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    quiz = models.ForeignKey(LessonQuiz, on_delete=models.CASCADE, related_name='questions', db_column='quiz_id')
    order = models.IntegerField(default=1)
    question = models.TextField()
    options = models.JSONField(default=list)
    correct_index = models.IntegerField(default=0)

    class Meta:
        managed = False
        db_table = 'QuizQuestion'
        ordering = ['order']


class QuizAttempt(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    quiz = models.ForeignKey(LessonQuiz, on_delete=models.CASCADE, related_name='attempts', db_column='quiz_id')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='quiz_attempts', db_column='user_id')
    answers = models.JSONField(default=list)
    score = models.IntegerField(default=0)
    max_score = models.IntegerField(default=0)
    passed = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'QuizAttempt'
        ordering = ['-created_at']


class StudentDocumentType(models.TextChoices):
    CERTIFICATE = 'CERTIFICATE', 'Сертификат'
    CONTRACT = 'CONTRACT', 'Договор / Оферта'
    WELCOME = 'WELCOME', 'Welcome Letter'
    OTHER = 'OTHER', 'Другой документ'


class StudentDocument(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='documents', db_column='user_id')
    doc_type = models.CharField(max_length=24, choices=StudentDocumentType.choices, default=StudentDocumentType.CERTIFICATE)
    title = models.CharField(max_length=255)
    media_asset = models.ForeignKey(MediaAsset, on_delete=models.SET_NULL, null=True, blank=True, db_column='media_asset_id')
    file_url = models.CharField(max_length=500, blank=True, default='')
    issued_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='issued_documents', db_column='issued_by_id')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'StudentDocument'
        ordering = ['-created_at']


class ReferralStatus(models.TextChoices):
    PENDING = 'PENDING', 'Ожидает подтверждения'
    APPROVED = 'APPROVED', 'Подтверждён'
    REJECTED = 'REJECTED', 'Отклонён'


class ReferralReward(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    referrer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='referral_rewards', db_column='referrer_id')
    referred_user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='referral_source', db_column='referred_user_id')
    reward_coins = models.IntegerField(default=1000)
    status = models.CharField(max_length=16, choices=ReferralStatus.choices, default=ReferralStatus.PENDING)
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_referrals', db_column='approved_by_id')
    created_at = models.DateTimeField(default=timezone.now)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = 'ReferralReward'
        ordering = ['-created_at']


class FeedbackCategory(models.TextChoices):
    COMPLAINT = 'COMPLAINT', 'Жалоба'
    SUGGESTION = 'SUGGESTION', 'Предложение'
    MENTOR_APPLICATION = 'MENTOR_APPLICATION', 'Заявка в менторы/преподаватели'


class FeedbackStatus(models.TextChoices):
    NEW = 'NEW', 'Новое'
    REVIEWED = 'REVIEWED', 'Рассмотрено'
    CLOSED = 'CLOSED', 'Закрыто'


class StudentFeedback(models.Model):
    id = models.CharField(primary_key=True, max_length=64, default=generate_uuid, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='feedbacks', db_column='user_id')
    category = models.CharField(max_length=32, choices=FeedbackCategory.choices, default=FeedbackCategory.SUGGESTION)
    subject = models.CharField(max_length=255)
    message = models.TextField()
    status = models.CharField(max_length=16, choices=FeedbackStatus.choices, default=FeedbackStatus.NEW)
    staff_reply = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        managed = False
        db_table = 'StudentFeedback'
        ordering = ['-created_at']
