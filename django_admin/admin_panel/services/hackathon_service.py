from uuid import NAMESPACE_URL, uuid5

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from admin_panel.models import Hackathon, HackathonStatus, HackathonSubmission, HackathonTeam, RoleChoices, ScoreAdjustment, User
from admin_panel.services.group_service import normalize_group_number, with_normalized_group


class HackathonConflict(APIException):
    status_code = 409


def can_enter(hackathon, user):
    if user.role == RoleChoices.ADMIN:
        return True
    if not isinstance(hackathon.allowed_groups, list):
        return False
    allowed = {normalize_group_number(group) for group in hackathon.allowed_groups if isinstance(group, str)}
    return not hackathon.allowed_groups or normalize_group_number(user.group_number) in allowed - {''}


def find_hackathon(hackathon_id, user, *, lock=False):
    queryset = Hackathon.objects.select_for_update() if lock else Hackathon.objects.all()
    hackathon = queryset.filter(pk=hackathon_id).first()
    if hackathon is None or not can_enter(hackathon, user):
        raise NotFound('Хакатон недоступен.')
    return hackathon


def groupmates(user):
    group = normalize_group_number(user.group_number)
    students = User.objects.filter(role=RoleChoices.STUDENT, is_active=True).exclude(pk=user.pk)
    if not group:
        return students.none()
    return with_normalized_group(students).filter(normalized_group=group).order_by('name', 'login', 'id')


@transaction.atomic
def register_team(hackathon_id, student, name, member_ids):
    hackathon = find_hackathon(hackathon_id, student, lock=True)
    expected_ids = {student.pk, *member_ids}
    users = User.objects.select_for_update().filter(pk__in=expected_ids, role=RoleChoices.STUDENT, is_active=True).order_by('id')
    roster = {member.pk: member for member in users}
    captain = roster.get(student.pk)
    if captain is None or not can_enter(hackathon, captain):
        raise NotFound('Хакатон недоступен.')
    if hackathon.status_at(timezone.now()) != HackathonStatus.ACTIVE:
        raise HackathonConflict('Регистрация закрыта.')
    group = normalize_group_number(captain.group_number)
    if set(roster) != expected_ids or (member_ids and (not group or any(
        normalize_group_number(member.group_number) != group for member in roster.values()
    ))):
        raise ValidationError({'memberIds': 'Выберите действующих студентов из своей группы.'})
    if hackathon.teams.filter(members__pk__in=expected_ids).exists():
        raise HackathonConflict('Кто-то из выбранных участников уже состоит в команде этого хакатона.')
    team = HackathonTeam.objects.create(hackathon=hackathon, name=name, captain=captain)
    team.members.add(*roster.values())
    return team


@transaction.atomic
def submit_solution(hackathon_id, student, **fields):
    hackathon = find_hackathon(hackathon_id, student, lock=True)
    team = hackathon.teams.filter(captain=student).first()
    if team is None:
        raise PermissionDenied('Отправить решение может только капитан команды.')
    now = timezone.now()
    if hackathon.status_at(now) != HackathonStatus.ACTIVE:
        raise HackathonConflict('Приём решений закрыт.')
    work = HackathonSubmission.objects.filter(team=team).first()
    if work is None:
        return HackathonSubmission.objects.create(team=team, submitted_at=now, **fields)
    if any(getattr(work, field) != value for field, value in fields.items()):
        for field, value in fields.items():
            setattr(work, field, value)
        work.submitted_at = now
        work.save(update_fields=[*fields, 'submitted_at'])
    return work


@transaction.atomic
def finalize_hackathon(hackathon_id, author):
    hackathon = Hackathon.objects.select_for_update().get(pk=hackathon_id)
    if hackathon.status == HackathonStatus.FINISHED:
        return False
    if timezone.now() < hackathon.ends_at:
        raise HackathonConflict('Итоги доступны после дедлайна.')
    works = HackathonSubmission.objects.filter(team__hackathon=hackathon)
    if works.filter(mentor_score__isnull=True).exists():
        raise HackathonConflict('Сначала оцените все отправленные работы.')
    podium = list(works.order_by('-mentor_score', 'submitted_at', 'id').prefetch_related('team__members')[:3])
    prizes = (hackathon.prize_1_coins, hackathon.prize_2_coins, hackathon.prize_3_coins)
    for place, (work, prize) in enumerate(zip(podium, prizes), start=1):
        work.place = place
        work.save(update_fields=['place'])
        if prize:
            for member in work.team.members.all():
                ScoreAdjustment.objects.get_or_create(
                    idempotency_key=str(uuid5(NAMESPACE_URL, f'merts.hackathon:{hackathon.pk}:{member.pk}')),
                    defaults={'user': member, 'admin': author, 'amount': prize, 'month': max(1, member.current_month),
                              'counts_toward_score': False, 'reason': f'Хакатон «{hackathon.title}», место {place}'},
                )
    hackathon.status = HackathonStatus.FINISHED
    hackathon.save(update_fields=['status'])
    return True
