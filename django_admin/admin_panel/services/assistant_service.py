import json
import logging

from django.conf import settings
from django.utils import timezone

from admin_panel.models import ScheduleSession, Submission, User
from admin_panel.services.ai_review_service import completion_text, request_ai_completion
from admin_panel.services.learning_service import current_tasks
from admin_panel.services.tabel_service import compute_student_tabel

logger = logging.getLogger(__name__)

ASSISTANT_SYSTEM_PROMPT = (
    'Ты учебный AI-ассистент MertsPlatform. Отвечай кратко, дружелюбно и по-русски '
    'на основе предоставленного JSON-контекста (расписание, задания, табель и скидка). '
    'Никогда не выдумывай данные, которых нет в контексте.'
)


def build_student_context(student: User) -> tuple[dict, list[dict]]:
    now = timezone.now()
    next_sessions = []
    if student.study_group_id:
        for s in ScheduleSession.objects.filter(group_id=student.study_group_id, starts_at__gte=now).order_by('starts_at')[:3]:
            next_sessions.append({
                'title': s.title,
                'startsAt': s.starts_at.isoformat(),
                'room': s.room,
                'floor': s.floor,
                'lessonType': s.lesson_type,
            })

    tasks = [
        {
            'id': t.id,
            'title': t.title,
            'month': t.month,
            'deadline': t.deadline.isoformat() if t.deadline else None,
        }
        for t in current_tasks(student)[:10]
    ]

    latest_sub_count = Submission.objects.filter(user=student).count()
    tabel = compute_student_tabel(student, [max(1, student.current_month or 1)])
    month_summary = tabel[0] if tabel else {}

    sources = [
        {'type': 'schedule', 'label': f'Расписание ({len(next_sessions)} ближайших)'},
        {'type': 'tasks', 'label': f'Задания месяца ({len(tasks)})'},
        {'type': 'tabel', 'label': f'Табель (месяц {max(1, student.current_month or 1)})'},
    ]

    ctx = {
        'group': student.group_number,
        'currentMonth': student.current_month,
        'nextLessons': next_sessions,
        'tasks': tasks,
        'submissionsCount': latest_sub_count,
        'tabel': month_summary,
    }
    return ctx, sources


def ask_student_assistant(student: User, question: str) -> tuple[str, list[dict]]:
    ctx, sources = build_student_context(student)
    api_key = getattr(settings, 'AI_REVIEW_API_KEY', '') or ''
    if api_key:
        try:
            prompt = json.dumps({'context': ctx, 'question': question[:1200]}, ensure_ascii=False)
            resp = request_ai_completion(
                api_key=api_key,
                system_prompt=ASSISTANT_SYSTEM_PROMPT,
                user_prompt=prompt,
                max_tokens=480,
                timeout=12.0,
            )
            resp.raise_for_status()
            reply = completion_text(resp)
            if reply:
                return reply, sources
        except Exception as exc:
            logger.warning('Assistant AI fallback (%s)', type(exc).__name__)

    parts = []
    if ctx['nextLessons']:
        nxt = ctx['nextLessons'][0]
        parts.append(f"Ближайшее занятие: «{nxt['title']}» ({nxt['startsAt']}, формат: {nxt['lessonType']}).")
    else:
        parts.append('Ближайших запланированных занятий в расписании пока нет.')

    parts.append(f"Активных заданий в текущем месяце: {len(ctx['tasks'])}.")
    t = ctx.get('tabel') or {}
    if t:
        parts.append(
            f"Табель за месяц {t.get('month')}: посещений {t.get('attendance', {}).get('total', 0)}, "
            f"баллы ДЗ {t.get('homework', {}).get('total', 0)}/80, "
            f"контрольные {t.get('controlWorks', {}).get('total', 0)}/100, "
            f"расчётная скидка {t.get('discountSom', 0)} сом."
        )
    return ' '.join(parts), sources
