from django.db import transaction

from admin_panel.models import (
    AttendanceRecord,
    AttendanceStatus,
    ControlWorkScore,
    DiscountRegulation,
    StandUpScore,
    User,
)
from admin_panel.services.score_service import latest_accepted

DEFAULT_DISCOUNT_TIERS = (
    (5000, 76, 80, 95, 100, 8, 1),
    (4000, 71, 75, 80, 100, 6, 2),
    (3000, 65, 70, 80, 100, 6, 3),
    (2500, 65, 80, 50, 79, 6, 4),
    (2000, 55, 64, 80, 100, 6, 5),
    (1000, 55, 64, 50, 79, 6, 6),
)


@transaction.atomic
def ensure_default_discount_regulations() -> list[DiscountRegulation]:
    existing = list(DiscountRegulation.objects.order_by('-amount_som', 'order'))
    if existing:
        return existing
    created = []
    for amount, min_hw, max_hw, min_test, max_test, min_att, order in DEFAULT_DISCOUNT_TIERS:
        created.append(
            DiscountRegulation.objects.create(
                amount_som=amount,
                min_hw_point=min_hw,
                max_hw_point=max_hw,
                min_test_point=min_test,
                max_test_point=max_test,
                min_attendance_count=min_att,
                is_active=True,
                order=order,
            )
        )
    return created


def calculate_discount_som(hw_total: int, control_total: int, attendance_count: int) -> int:
    rules = ensure_default_discount_regulations()
    for rule in rules:
        if not rule.is_active:
            continue
        if (
            rule.min_hw_point <= hw_total <= rule.max_hw_point
            and rule.min_test_point <= control_total <= rule.max_test_point
            and attendance_count >= rule.min_attendance_count
        ):
            return rule.amount_som
    return 0


def compute_student_tabel(student: User, months: list[int] | None = None) -> list[dict]:
    if not months:
        max_m = min(24, max(student.current_month or 1, 1))
        months = list(range(1, max_m + 1))

    att_rows = AttendanceRecord.objects.filter(user=student, month__in=months)
    att_map = {(r.month, r.lesson_number): r.status for r in att_rows}

    standup_map = {
        r.month: r.score
        for r in StandUpScore.objects.filter(user=student, month__in=months)
    }

    cw_map = {
        (r.month, r.work_number): {'score': r.score, 'comment': r.comment}
        for r in ControlWorkScore.objects.filter(user=student, month__in=months)
    }

    accepted_subs = latest_accepted(
        student.submissions.select_related('task').filter(task__month__in=months)
    )
    hw_by_month_order: dict[tuple[int, int], int] = {}
    for sub in accepted_subs:
        key = (sub.task.month, sub.task.order)
        hw_by_month_order[key] = min(10, max(0, int(sub.score or 0)))

    result = []
    for m in months:
        att_lessons = {}
        att_total = 0
        for lesson_num in range(1, 9):
            st = att_map.get((m, lesson_num), AttendanceStatus.ABSENT)
            att_lessons[str(lesson_num)] = st
            if st in (AttendanceStatus.OFFLINE, AttendanceStatus.ONLINE):
                att_total += 1

        hw_lessons = {}
        hw_total = 0
        for lesson_num in range(1, 9):
            pts = hw_by_month_order.get((m, lesson_num))
            hw_lessons[str(lesson_num)] = pts
            if pts is not None:
                hw_total += pts
        hw_total = min(80, hw_total)

        cw1 = cw_map.get((m, 1), {'score': 0, 'comment': ''})
        cw2 = cw_map.get((m, 2), {'score': 0, 'comment': ''})
        cw_total = min(100, int(cw1['score']) + int(cw2['score']))

        discount_som = calculate_discount_som(hw_total, cw_total, att_total)

        result.append({
            'month': m,
            'attendance': {'lessons': att_lessons, 'total': att_total},
            'homework': {'lessons': hw_lessons, 'total': hw_total, 'standUp': standup_map.get(m, 0)},
            'controlWorks': {
                'work1': cw1['score'],
                'comment1': cw1['comment'],
                'work2': cw2['score'],
                'comment2': cw2['comment'],
                'total': cw_total,
            },
            'discountSom': discount_som,
        })
    return result
