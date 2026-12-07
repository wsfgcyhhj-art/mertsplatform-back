from collections import Counter
from datetime import datetime, time, timedelta
from io import BytesIO
import os
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from admin_panel.management.demo_curriculum import CURRICULUM
from admin_panel.models import (
    Achievement, AuthVignetteItem, Hackathon, HackathonSubmission, HackathonTeam, Lesson, MediaAsset,
    MonthlyScoreArchive, PlatformSetting, RoleChoices, ScoreAdjustment, ShopItemTypeChoices, ShopOrder, ShopOrderStatus,
    ShopProduct, SkillStatus, SkillStatusOverride, StudyGroup, Submission, SubmissionStatusChoices, Task, User, UserAchievement,
)
from admin_panel.services.group_service import DEMO_GROUP_NAMES as GROUPS
from admin_panel.services.hackathon_service import finalize_hackathon
from admin_panel.services.media_service import validate_image_buffer

COURSE_TZ = ZoneInfo('Asia/Bishkek')
STUDENTS = (
    ('alex', 'Алексей Ким', 0, 14, 'gold'), ('alina', 'Алина Абдиева', 0, 10, 'neon'),
    ('timur', 'Тимур Исаев', 0, 7, 'flame'), ('dana', 'Дана Ли', 0, 5, 'cyber'),
    ('marat', 'Марат Садыков', 0, 3, 'gold'), ('sara', 'Сара Токтосунова', 1, 9, 'neon'),
    ('beka', 'Бека Асанов', 1, 2, 'cyber'), ('nina', 'Нина Ковалёва', 2, 0, 'flame'),
)
PRODUCTS = (
    ('Худи Merts Academy', 'PHYSICAL', 180, 12, 'HOODIE', ''),
    ('Набор стикеров Dev', 'PHYSICAL', 45, 24, 'STICKERS', ''),
    ('Термокружка', 'PHYSICAL', 130, 10, 'THERMO', ''),
    ('Щит заморозки стрика', 'STREAK_FREEZE', 55, 30, 'SHIELD', ''),
    ('Продление дедлайна +24ч', 'DEADLINE_EXTEND', 70, 30, '+24H', ''),
    ('Золотая рамка', 'AVATAR_FRAME', 95, 24, 'GOLD', 'gold'),
    ('Кибер-рамка', 'AVATAR_FRAME', 105, 24, 'CYBER', 'cyber'),
)
AWARDS = (
    ('start', 'Старт в группе'), ('notes', 'Автор конспекта'), ('pair', 'Парное программирование'),
    ('debug', 'Ловец ошибок'), ('speaker', 'Первый питч'), ('mentor', 'Помощь команде'),
)
EVENTS = (
    ('sprint', 'AI Web Sprint 2026', -2, 5, (500, 300, 150), 'ACTIVE'),
    ('landing', 'Landing Page Battle', -14, -7, (450, 250, 120), 'JUDGING'),
    ('weekend', 'Fullstack Weekend', 10, 13, (600, 350, 200), 'UPCOMING'),
)
TEAMS = (('Код и кофе', ('alex', 'alina')), ('Соло Тимур', ('timur',)), ('Чистый интерфейс', ('dana', 'marat')))
BRANCHES = ('Основы языка', 'Работа с DOM и событиями', 'Асинхронность и API', 'Архитектура и деплой')
GROUP_MONTHS = (1, 2, 1)
SKILL_COUNTS = {'alex': 5, 'alina': 4, 'timur': 3, 'dana': 2, 'marat': 2, 'sara': 5, 'beka': 3, 'nina': 1}
PYTHON_SKILLS = (
    ('Типы данных и коллекции Python', 'rfscVS0vtbw', 0, 'Коллекции'),
    ('Обработка ошибок и тестирование импорта', 'rfscVS0vtbw', 0, 'Проверка данных'),
)
ARCHITECTURE_SKILLS = (
    ('Компоненты и структура приложения', 'Ke90Tje7VS0', 3, 'Архитектор'),
    ('Сборка и публикация веб-приложения', 'Ke90Tje7VS0', 3, 'Деплой'),
)
PALETTE = ('#673ab7', '#065f73', '#9d3654', '#2b607b', '#28654f')


def demo_id(key):
    return str(uuid5(NAMESPACE_URL, f'mertsplatform:admin-showcase:v2:{key}'))


def demo_image(key, label, number, kind, owner_id=None):
    sizes = {'AVATAR': (256, 256), 'BANNER': (1600, 400), 'GENERAL': (640, 400)}
    width, height = sizes[kind]
    image = Image.new('RGB', (width, height), PALETTE[number % len(PALETTE)])
    draw = ImageDraw.Draw(image)
    draw.ellipse((width * .54, -height * .65, width * 1.22, height * .9), fill='#111827')
    draw.rounded_rectangle((12, 12, width - 12, height - 12), radius=24, outline='#efe7ff', width=3)
    draw.text((width // 2, height // 2), label, fill='white', anchor='mm',
              font=ImageFont.load_default(size=height // 5))
    payload = BytesIO()
    image.save(payload, format='PNG')
    content = validate_image_buffer(payload.getvalue(), 'image/png', kind=kind)
    return MediaAsset(id=demo_id(key), kind=kind, mime_type='image/webp', data=content,
                      owner_id=owner_id, size_bytes=len(content))


class Showcase:
    def __init__(self):
        self.now = timezone.now()
        self.created = Counter()

    def add(self, model, key, **fields):
        pk = demo_id(key)
        row = model.objects.filter(pk=pk).first()
        if row is not None:
            return row
        row = model(pk=pk, **fields)
        # Avoid Telegram dispatch and automatic grading for synthetic records.
        model.objects.bulk_create([row])
        self.created[model.__name__] += 1
        return row

    def media(self, key, label, number, kind, owner_id=None):
        pk = demo_id(key)
        if not MediaAsset.objects.filter(pk=pk).exists():
            demo_image(key, label, number, kind, owner_id).save(force_insert=True)
            self.created['MediaAsset'] += 1
        return f'/api/v1/media/{pk}'

    def seed_people(self):
        groups = [self.add(StudyGroup, f'group:{i}', name=name, month=GROUP_MONTHS[i])
                  for i, name in enumerate(GROUPS)]
        for group, month in zip(groups, GROUP_MONTHS):
            StudyGroup.objects.filter(pk=group.pk).exclude(month=month).update(month=month)
        mentor_id = demo_id('user:mentor')
        avatar = self.media('avatar:mentor', 'MENTOR', 0, 'AVATAR', mentor_id)
        self.mentor = self.add(User, 'user:mentor', login='demo_mentor', name='Демо-ментор',
                               role=RoleChoices.ADMIN, is_active=False, password_hash=make_password(None),
                               avatar_url=avatar, is_public_portfolio=False)
        self.students = {}
        locked_hash = None
        for index, (login, name, group, streak, frame) in enumerate(STUDENTS):
            pk = demo_id(f'user:{login}')
            if not User.objects.filter(pk=pk).exists() and locked_hash is None:
                password = os.environ.get('MERTS_DEMO_PASSWORD', '')
                if not 8 <= len(password) <= 1024:
                    raise CommandError('Укажите пароль демо-студентов в MERTS_DEMO_PASSWORD.')
                locked_hash = make_password(password)
            avatar = self.media(f'avatar:{login}', login[:2].upper(), index, 'AVATAR', pk)
            banner = self.media(f'banner:{login}', 'MERTS / ' + login.upper(), index, 'BANNER', pk)
            student = self.students[login] = self.add(
                User, f'user:{login}', login='demo_' + login, name=name, role=RoleChoices.STUDENT,
                mentor=self.mentor, study_group=groups[group], group_number=GROUPS[group],
                current_month=GROUP_MONTHS[group], password_hash=locked_hash, streak_count=streak,
                streak_freezes=index % 3, deadline_boosters=index % 2, unlocked_avatar_frames=[frame],
                active_avatar_frame=frame, is_public_portfolio=True, avatar_url=avatar, banner_url=banner,
                last_active_date=self.now - timedelta(days=8 if streak == 0 else 0),
            )
            if (student.study_group_id, student.group_number, student.current_month) != (
                groups[group].pk, GROUPS[group], GROUP_MONTHS[group],
            ):
                student.study_group = groups[group]
                student.group_number = GROUPS[group]
                student.current_month = GROUP_MONTHS[group]
                student.save(update_fields=('study_group', 'group_number', 'current_month'))

    def skill(self, group, index, title, video, branch, badge, *, summary='', month=None):
        key = f'lesson:{group}:{index}'
        fields = {
            'title': f'[DEMO] {title}', 'youtube_id': video, 'video_link': f'https://www.youtube.com/watch?v={video}',
            'group_number': GROUPS[group], 'month': month or GROUP_MONTHS[group], 'order': index % 8 + 1,
            'lesson_summary': summary, 'skill_branch': BRANCHES[branch], 'skill_badge': badge,
            'force_unlocked': False,
        }
        lesson = self.add(Lesson, key, **fields)
        Lesson.objects.filter(pk=lesson.pk).exclude(**fields).update(**fields)
        return lesson

    def seed_curriculum(self):
        self.tasks = {}
        self.skills = {group: [] for group in range(len(GROUPS))}
        for group, (topic, entries) in enumerate(CURRICULUM):
            month = GROUP_MONTHS[group]
            tasks = []
            for index, (lesson, video, title, description, material, repo, hint) in enumerate(entries):
                branch = 0 if group == 0 else 1 + index // 2
                summary = '\n\n'.join((
                    f'Цель урока «{lesson}» — освоить приёмы ветки «{BRANCHES[branch]}» и объяснить, какую задачу решает каждый из них.',
                    f'Практика урока. {description}',
                    f'Типичная ловушка. {hint}',
                    'Самопроверка. Сначала придумайте простой вход и ожидаемый результат. Затем проверьте пустой ввод, пограничное значение и повторный запуск.',
                ))
                badges = ('Типы', 'Алгоритмы', 'Функции', 'Коллекции') if group == 0 else (
                    'DOM', 'События', 'Запросы', 'Отмена запроса',
                )
                self.skills[group].append(
                    self.skill(group, index, lesson, video, branch, badges[index], summary=summary),
                )
                tasks.append(self.add(
                    Task, f'task:{group}:{index}', title=f'[DEMO] {title}', description=description,
                    group_number=GROUPS[group], month=month, order=index + 1, topic=topic,
                    has_score=True, is_bonus=index == 3, max_score=(10, 15, 20, 30)[index],
                    deadline=self.deadline(index * 3 - 3), example_link=repo, attachment_link=material,
                ))
            self.tasks[group] = tasks
        self.tasks[2] = [
            self.add(Task, f'task:2:{index}', title=f'[DEMO] {title}', description=description,
                     topic='Python', group_number=GROUPS[2], month=1, order=index + 1,
                     is_bonus=index == 1, max_score=15 + index * 10, deadline=self.deadline(3))
            for index, (title, description) in enumerate((
                ('Сводка расходов', 'Прочитайте CSV и посчитайте итог по категориям. Обработайте пустые и пропущенные значения.'),
                ('Проверка импорта', 'Добавьте тесты для неверных типов, повторяющихся строк и файла без заголовка.'),
            ))
        ]

        basics = CURRICULUM[0][1]
        web = CURRICULUM[1][1]
        dom_api = tuple((entry[0], entry[1], branch, badge) for entry, branch, badge in zip(
            web, (1, 1, 2, 2), ('DOM', 'События', 'Запросы', 'Отмена запроса'),
        ))
        review = tuple((entry[0], entry[1], 0, badge) for entry, badge in zip(basics[:2], ('Типы', 'Алгоритмы')))
        additions = (
            (*dom_api[:3], ARCHITECTURE_SKILLS[1]),
            ((*basics[2][:2], 0, 'Функции'), review[1], *ARCHITECTURE_SKILLS),
            (*PYTHON_SKILLS, *dom_api, *ARCHITECTURE_SKILLS),
        )
        for group, entries in enumerate(additions):
            for index, (title, video, branch, badge) in enumerate(entries, start=len(self.skills[group])):
                self.skills[group].append(self.skill(group, index, title, video, branch, badge))
        for index, (title, video, branch, badge) in enumerate(review, start=8):
            self.skill(1, index, title, video, branch, badge, month=1)

    def deadline(self, days):
        date = timezone.localdate(self.now, COURSE_TZ) + timedelta(days=days)
        return datetime.combine(date, time(23, 59), tzinfo=COURSE_TZ)

    def seed_progress(self):
        badges = [self.add(Achievement, f'award:{key}', code=f'demo_{key}', title=f'[DEMO] {title}',
                           description='Ручная награда за вклад в учебный проект.',
                           trigger_type='MANUAL', points=10) for key, title in AWARDS]
        S = SubmissionStatusChoices
        for index, (login, _, group, _, _) in enumerate(STUDENTS):
            student = self.students[login]
            tasks = self.tasks[group]
            attempts = [(0, 1, S.ACCEPTED), (1, 1, S.REVISION), (1, 2, S.ACCEPTED)]
            if len(tasks) > 2:
                attempts.append((2, 1, S.SENT if index < 6 else S.IN_REVIEW))
            for position, version, status in attempts:
                task = tasks[position]
                submitted = self.now - timedelta(hours=(2 if status == S.SENT else 48 - version * 4) + index)
                accepted = status == S.ACCEPTED
                reviewed = submitted + timedelta(hours=2) if status in (S.ACCEPTED, S.REVISION) else None
                self.add(
                    Submission, f'work:{login}:{position}:{version}', user=student, task=task, version=version,
                    comment='[DEMO] Учебная сдача с публичным примером.',
                    solution_link=task.example_link or 'https://github.com/pallets/click',
                    reviewer=self.mentor if status != S.SENT else None, status=status,
                    score=task.max_score - index % 4 if accepted else None, was_revised=version > 1,
                    reviewer_comment=('Критерии выполнены, крайние случаи проверены.' if accepted else
                                      'Проверьте пустой набор данных и повторяющиеся записи.' if status != S.SENT else ''),
                    ai_feedback='Проверьте тесты для пустого набора, повторов и неверного типа входа.' if status != S.SENT else None,
                    reviewed_at=reviewed, ai_reviewed_at=reviewed, created_at=submitted, updated_at=submitted,
                )
            # Демонстрационные отметки наставника дополняют показанные в кабинете сдачи.
            skill_marks = {lesson.pk: SkillStatus.COMPLETED for lesson in self.skills[group][:SKILL_COUNTS[login]]}
            if login == 'marat':
                skill_marks[self.skills[group][4].pk] = SkillStatus.ACTIVE
            overrides = SkillStatusOverride.objects.filter(user=student, lesson__in=self.skills[group])
            overrides.exclude(lesson_id__in=skill_marks).delete()
            for lesson_id, status in skill_marks.items():
                _, created = overrides.update_or_create(user=student, lesson_id=lesson_id, defaults={'status': status})
                if created:
                    self.created['SkillStatusOverride'] += 1
            for badge in badges[:2 + index % 5]:
                self.add(UserAchievement, f'earned:{login}:{badge.code}', user=student, achievement=badge)
            for number, (amount, reason) in enumerate(((220, 'Приветственный бонус'), (25, 'Помощь одногруппникам'), (-10, 'Пропуск вебинара'))):
                self.add(ScoreAdjustment, f'points:{login}:{number}', user=student, admin=self.mentor,
                         month=student.current_month, amount=amount, reason=f'[DEMO] {reason}')
            self.add(MonthlyScoreArchive, f'archive:{login}', user=student, month=student.current_month,
                     final_score=student.calculate_total_score(), tasks_accepted_count=2, final_rank=index + 1)

    def seed_shop(self):
        products = []
        for index, (title, kind, price, stock, label, frame) in enumerate(PRODUCTS):
            cover = self.media(f'cover:{index}', label, index, 'GENERAL')
            products.append(self.add(
                ShopProduct, f'product:{index}', title=f'[DEMO] {title}', description='Демонстрационный товар.',
                image_url=cover, stock=stock, price_som=price * 5, price_coins=price,
                item_type=ShopItemTypeChoices(kind), order=500 + index,
                metadata={'demoShowcase': True, **({'frameSlug': frame} if frame else {})},
            ))
        for index, (student, product) in enumerate(zip(self.students.values(), (products[i] for i in (0, 1, 2, 1, 2)))):
            pending = index % 2 == 0
            self.add(ShopOrder, f'order:{index}', user=student, product=product, price_coins=product.price_coins,
                     status=ShopOrderStatus.PENDING if pending else ShopOrderStatus.COMPLETED,
                     comment='[DEMO] Выдача товара не требуется.', created_at=self.now - timedelta(days=index),
                     processed_at=None if pending else self.now, processed_by='' if pending else 'demo_mentor')

    def seed_events(self):
        showcases = (
            ('https://github.com/mdn/dom-examples', 'https://mdn.github.io/dom-examples/web-storage/'),
            ('https://github.com/mdn/dom-examples', 'https://mdn.github.io/dom-examples/web-workers/simple-web-worker/'),
            ('https://github.com/mdn/dom-examples', 'https://mdn.github.io/dom-examples/drag-and-drop/'),
        )
        for key, title, start, end, prizes, status in EVENTS:
            event = self.add(
                Hackathon, f'event:{key}', title=f'[DEMO] {title}', description='Практический спринт для учебных групп.',
                case_brief='Соберите прототип сервиса учебных материалов. Покажите мобильный интерфейс, поиск и пустое состояние. В питче объясните решения команды.',
                starts_at=self.now + timedelta(days=start), ends_at=self.now + timedelta(days=end),
                allowed_groups=[], status=status,
                prize_1_coins=prizes[0], prize_2_coins=prizes[1], prize_3_coins=prizes[2],
            )
            if event.allowed_groups != []:
                event.allowed_groups = []
                event.save(update_fields=['allowed_groups'])
            if key == 'weekend':
                continue
            for index, (name, logins) in enumerate(TEAMS):
                team = self.add(HackathonTeam, f'team:{key}:{index}', hackathon=event, name=f'[DEMO] {name}',
                                captain=self.students[logins[0]])
                if not team.members.exists():
                    team.members.add(*(self.students[login] for login in logins))
                    self.created['HackathonTeam_members'] += len(logins)
                if key == 'sprint' and index == 2:
                    continue
                repo, live = showcases[index]
                if not HackathonSubmission.objects.filter(team=team).exists():
                    HackathonSubmission.objects.create(
                        team=team, github_url=repo, deploy_url=live,
                        pitch_note='[DEMO] Прототип с адаптивной витриной материалов и понятными пустыми состояниями.',
                        submitted_at=self.now - timedelta(days=8 if key == 'landing' else 1, hours=index),
                        mentor_score=(96, 89, 82)[index] if key == 'landing' else None,
                        mentor_comment='Кейс раскрыт. Сильные стороны — навигация и мобильная версия.' if key == 'landing' else '',
                    )
                    self.created['HackathonSubmission'] += 1
            if key == 'landing' and finalize_hackathon(event.pk, self.mentor):
                self.created['ScoreAdjustment'] += sum(len(logins) for _, logins in TEAMS)


def clear_showcase():
    logins = [student[0] for student in STUDENTS]
    user_ids = [demo_id(f'user:{login}') for login in ('mentor', *logins)]
    group_ids = [demo_id(f'group:{index}') for index in range(len(GROUPS))]
    users = User.objects.filter(pk__in=user_ids, login__in=[f'demo_{login}' for login in ('mentor', *logins)])
    groups = StudyGroup.objects.filter(pk__in=group_ids, name__in=GROUPS)
    teams = HackathonTeam.objects.filter(
        pk__in=[demo_id(f'team:{key}:{i}') for key in ('sprint', 'landing') for i in range(len(TEAMS))],
        name__startswith='[DEMO]', captain__in=users,
    )
    outsiders = User.objects.exclude(pk__in=users.values('pk'))
    if (outsiders.filter(Q(mentor__in=users) | Q(study_group__in=groups) | Q(group_number__in=GROUPS)).exists()
            or teams.filter(members__in=outsiders).exists()
            or Submission.objects.exclude(user__in=users).filter(reviewer__in=users).exists()):
        raise CommandError('Очистка отменена. Найдена связь с аккаунтом вне демонабора.')

    product_ids = [demo_id(f'product:{i}') for i in range(len(PRODUCTS))]
    media_keys = ['avatar:mentor', *(f'avatar:{login}' for login in logins),
                  *(f'banner:{login}' for login in logins), *(f'cover:{i}' for i in range(len(PRODUCTS)))]
    media_ids = [demo_id(key) for key in media_keys]
    media_urls = [f'/api/v1/media/{pk}' for pk in media_ids]
    settings_references = Q()
    for pk in media_ids:
        settings_references |= Q(value__contains=pk)
    if (AuthVignetteItem.objects.filter(media_asset_id__in=media_ids).exists()
            or PlatformSetting.objects.filter(settings_references).exists()
            or outsiders.filter(Q(avatar_url__in=media_urls) | Q(banner_url__in=media_urls)).exists()
            or ShopProduct.objects.exclude(pk__in=product_ids).filter(image_url__in=media_urls).exists()):
        raise CommandError('Очистка отменена. Демоизображения используются вне демонабора.')

    cleanup = (
        HackathonSubmission.objects.filter(team__in=teams),
        teams,
        Hackathon.objects.filter(pk__in=[demo_id(f'event:{key}') for key, *_ in EVENTS], title__startswith='[DEMO]'),
        ShopOrder.objects.filter(user__in=users, product_id__in=product_ids, comment__startswith='[DEMO]'),
        ShopProduct.objects.filter(pk__in=product_ids, title__startswith='[DEMO]'),
        Submission.objects.filter(user__in=users, comment__startswith='[DEMO]'),
        ScoreAdjustment.objects.filter(user__in=users, admin__in=users).filter(
            Q(reason__startswith='[DEMO]') | Q(reason__startswith='Хакатон «[DEMO]')),
        UserAchievement.objects.filter(user__in=users),
        MonthlyScoreArchive.objects.filter(pk__in=[demo_id(f'archive:{login}') for login in logins], user__in=users),
        Achievement.objects.filter(pk__in=[demo_id(f'award:{key}') for key, _ in AWARDS], code__startswith='demo_'),
        Task.objects.filter(pk__in=[demo_id(f'task:{g}:{i}') for g in range(3) for i in range(4)], title__startswith='[DEMO]'),
        Lesson.objects.filter(pk__in=[demo_id(f'lesson:{g}:{i}') for g in range(len(GROUPS)) for i in range(10)],
                              title__startswith='[DEMO]'),
        users,
        groups,
        MediaAsset.objects.filter(pk__in=media_ids),
    )
    counts = Counter()
    for queryset in cleanup:
        _, deleted = queryset.delete()
        for label, count in deleted.items():
            counts[label.split('.')[-1]] += count
    return counts


class Command(BaseCommand):
    help = 'Создаёт отдельный демонабор для Django Admin и учебных разделов.'

    def add_arguments(self, parser):
        parser.add_argument('--clear', action='store_true', help='Удалить записи этого демонабора.')

    def handle(self, *args, **options):
        try:
            with transaction.atomic():
                if connection.vendor == 'postgresql':
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_advisory_xact_lock(hashtext('merts.seed_demo_data'))")
                if options['clear']:
                    counts = clear_showcase()
                else:
                    showcase = Showcase()
                    showcase.seed_people()
                    showcase.seed_curriculum()
                    showcase.seed_progress()
                    showcase.seed_shop()
                    showcase.seed_events()
                    counts = showcase.created
        except IntegrityError as exc:
            raise CommandError('Операция отменена из-за конфликта идентификаторов или связанных записей.') from exc
        action = 'Удалено' if options['clear'] else 'Создано'
        self.stdout.write(f'{action} всего: {sum(counts.values())}')
        for model, count in sorted(counts.items()):
            self.stdout.write(f'{model}: {count}')
