from django.db.models import Q

from admin_panel.models import Lesson, Task
from admin_panel.services.group_service import normalize_group_number, with_normalized_group


def visible_lessons(user):
    group = normalize_group_number(user.group_number)
    return with_normalized_group(Lesson.objects.all()).filter(
        normalized_group__in={group, 'all'} - {''}, month__lte=max(1, user.current_month or 1),
    )


def current_tasks(user):
    group = normalize_group_number(user.group_number)
    return with_normalized_group(Task.objects.all()).filter(
        Q(normalized_group__in={'', 'all', group}) | Q(group_number__isnull=True),
        month=max(1, user.current_month or 1),
    ).order_by('order', 'created_at', 'id')


def roadmap_branches(user):
    from collections import defaultdict

    from admin_panel.models import LessonCompletion, Submission, SubmissionStatusChoices

    month = max(1, user.current_month or 1)
    group = normalize_group_number(user.group_number)
    lessons = list(visible_lessons(user).filter(month=month).order_by('order', 'created_at', 'id'))
    shared_orders = {lesson.order for lesson in lessons if normalize_group_number(lesson.group_number) == 'all'}
    group_orders = {lesson.order for lesson in lessons if normalize_group_number(lesson.group_number) != 'all'}
    replaced_orders = shared_orders & group_orders
    tasks = [
        task for task in current_tasks(user)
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
        active = not done and (not opened or lesson.force_unlocked)
        if not done:
            opened = True
        state = 'COMPLETED' if done else 'ACTIVE' if active else 'LOCKED'
        branches[lesson.skill_branch].append({
            'lessonId': lesson.pk, 'title': lesson.title, 'badge': lesson.skill_badge, 'order': lesson.order,
            'status': state, 'progress': 100 if done else round(100 * accepted / len(required)) if required else 0,
            'canMarkComplete': active and not required, 'tasks': linked,
        })
    return [{'name': name, 'nodes': nodes} for name, nodes in branches.items()]
