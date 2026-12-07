from collections import defaultdict

from django.db.models import Q

from admin_panel.models import (
    Lesson, LessonCompletion, SkillStatus, SkillStatusOverride, Submission, SubmissionStatusChoices, Task,
)
from admin_panel.services.group_service import normalize_group_number, with_normalized_group


def group_lessons(user):
    group = normalize_group_number(user.group_number)
    return with_normalized_group(Lesson.objects.all()).filter(
        normalized_group__in={group, 'all'} - {''},
    )


def visible_lessons(user):
    return group_lessons(user).filter(month__lte=max(1, user.current_month or 1))


def roadmap_months(lessons):
    return list(lessons.order_by('month').values_list('month', flat=True).distinct())


def current_tasks(user, month=None):
    if month is None:
        month = max(1, user.current_month or 1)
    group = normalize_group_number(user.group_number)
    return with_normalized_group(Task.objects.all()).filter(
        Q(normalized_group__in={'', 'all', group}) | Q(group_number__isnull=True),
        month=month,
    ).order_by('order', 'created_at', 'id')


def roadmap_branches(user, month):
    group = normalize_group_number(user.group_number)
    lessons = list(group_lessons(user).filter(month=month).order_by('order', 'created_at', 'id'))
    overrides = dict(SkillStatusOverride.objects.filter(user=user, lesson__month=month)
                     .values_list('lesson_id', 'status'))
    shared_orders = {lesson.order for lesson in lessons if normalize_group_number(lesson.group_number) == 'all'}
    group_orders = {lesson.order for lesson in lessons if normalize_group_number(lesson.group_number) != 'all'}
    replaced_orders = shared_orders & group_orders
    tasks = [
        task for task in current_tasks(user, month)
        if task.order not in replaced_orders or normalize_group_number(task.group_number) == group
    ]
    latest_status = {}
    for task_id, status in Submission.objects.filter(user=user, task_id__in=[task.pk for task in tasks]).order_by(
        'task_id', '-version', '-created_at', '-id',
    ).values_list('task_id', 'status'):
        latest_status.setdefault(task_id, status)
    completed = set(LessonCompletion.objects.filter(user=user, lesson__month=month).values_list('lesson_id', flat=True))
    tasks_by_order = defaultdict(list)
    # The curriculum uses the same order number for a lesson and its assignments.
    for task in tasks:
        tasks_by_order[task.order].append({
            'id': task.pk, 'title': task.title, 'topic': task.topic, 'isBonus': task.is_bonus,
            'submissionStatus': latest_status.get(task.pk),
        })

    branches = defaultdict(list)
    opened = False
    for lesson in lessons:
        if lesson.order in replaced_orders and normalize_group_number(lesson.group_number) == 'all':
            continue
        linked = tasks_by_order[lesson.order]
        required = [task for task in linked if not task['isBonus']]
        accepted = sum(task['submissionStatus'] == SubmissionStatusChoices.ACCEPTED for task in required)
        done = accepted == len(required) if required else lesson.pk in completed
        state = overrides.get(lesson.pk)
        if state is None:
            state = SkillStatus.COMPLETED if done else (
                SkillStatus.ACTIVE if not opened or lesson.force_unlocked else SkillStatus.LOCKED
            )
        if state != SkillStatus.COMPLETED:
            opened = True
        progress = 100 if state == SkillStatus.COMPLETED else (
            round(100 * accepted / len(required)) if required and not done else 0
        )
        branches[lesson.skill_branch].append({
            'lessonId': lesson.pk, 'title': lesson.title, 'badge': lesson.skill_badge, 'order': lesson.order,
            'status': state, 'progress': progress,
            'canMarkComplete': state == SkillStatus.ACTIVE and not required, 'tasks': linked,
        })
    return [{'name': name, 'nodes': nodes} for name, nodes in branches.items()]
