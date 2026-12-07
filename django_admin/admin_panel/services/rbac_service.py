from admin_panel.models import RoleChoices, StaffGroupAssignment, StudyGroup, User

ROLE_RANK = {
    RoleChoices.STUDENT: 0,
    RoleChoices.MENTOR: 1,
    RoleChoices.SENIOR_MENTOR: 2,
    RoleChoices.CURATOR: 3,
    RoleChoices.OWNER: 4,
    RoleChoices.ADMIN: 4,
}

ORDERED_ROLES = (
    RoleChoices.OWNER,
    RoleChoices.CURATOR,
    RoleChoices.SENIOR_MENTOR,
    RoleChoices.MENTOR,
    RoleChoices.STUDENT,
)

STAFF_ROLES = {
    RoleChoices.OWNER,
    RoleChoices.ADMIN,
    RoleChoices.CURATOR,
    RoleChoices.SENIOR_MENTOR,
    RoleChoices.MENTOR,
}


def canonical_role(role: str | None) -> str:
    if not role:
        return RoleChoices.STUDENT
    up = str(role).strip().upper()
    if up == RoleChoices.ADMIN:
        return RoleChoices.OWNER
    return up if up in ROLE_RANK else RoleChoices.STUDENT


def role_rank(role: str | None) -> int:
    return ROLE_RANK.get(canonical_role(role), 0)


def is_staff_user(user) -> bool:
    return bool(user and getattr(user, 'is_authenticated', False) and getattr(user, 'role', None) in STAFF_ROLES)


def get_available_roles(user) -> list[str]:
    if not user or not getattr(user, 'is_authenticated', False):
        return []
    base = canonical_role(getattr(user, 'role', None))
    base_rank = ROLE_RANK[base]
    roles = [r for r in ORDERED_ROLES if ROLE_RANK[r] <= base_rank]
    extra = getattr(user, 'assigned_roles', None) or []
    if isinstance(extra, list):
        max_extra = RoleChoices.OWNER if base == RoleChoices.OWNER else RoleChoices.CURATOR
        for item in extra:
            cand = canonical_role(item)
            if cand in ORDERED_ROLES and ROLE_RANK[cand] <= ROLE_RANK[max_extra] and cand not in roles:
                roles.append(cand)
    roles.sort(key=lambda r: ROLE_RANK[r], reverse=True)
    return roles


def get_active_role(user) -> str:
    if not user or not getattr(user, 'is_authenticated', False):
        return RoleChoices.STUDENT
    available = get_available_roles(user)
    active = getattr(user, 'active_role', None)
    if active:
        cand = canonical_role(active)
        if cand in available:
            return cand
    return canonical_role(getattr(user, 'role', None))


def subordinate_mentor_ids(user) -> list[str]:
    role = get_active_role(user)
    if role in (RoleChoices.OWNER, RoleChoices.CURATOR):
        return list(
            User.objects.filter(
                role__in=[RoleChoices.MENTOR, RoleChoices.SENIOR_MENTOR, RoleChoices.CURATOR, RoleChoices.OWNER, RoleChoices.ADMIN],
                is_active=True,
            ).values_list('id', flat=True)
        )
    if role == RoleChoices.SENIOR_MENTOR:
        ids = list(User.objects.filter(senior_mentor_id=user.pk, is_active=True).values_list('id', flat=True))
        if user.pk not in ids:
            ids.append(user.pk)
        return ids
    if role == RoleChoices.MENTOR:
        return [user.pk]
    return []


def managed_group_ids(user) -> list[str] | None:
    """Return None when user can access all groups, or explicit list of StudyGroup IDs."""
    role = get_active_role(user)
    if role in (RoleChoices.OWNER, RoleChoices.CURATOR):
        return None
    if role in (RoleChoices.SENIOR_MENTOR, RoleChoices.MENTOR):
        mentor_ids = subordinate_mentor_ids(user)
        ids = set(
            StaffGroupAssignment.objects.filter(user_id__in=mentor_ids).values_list('group_id', flat=True)
        )
        # Also include groups of students directly assigned to this mentor/subordinate mentors
        student_groups = User.objects.filter(
            mentor_id__in=mentor_ids, study_group_id__isnull=False
        ).values_list('study_group_id', flat=True)
        ids.update(student_groups)
        return list(ids)
    if getattr(user, 'study_group_id', None):
        return [user.study_group_id]
    return []


def managed_group_names(user) -> list[str] | None:
    gids = managed_group_ids(user)
    if gids is None:
        return None
    return list(StudyGroup.objects.filter(id__in=gids).values_list('name', flat=True))


def can_manage_user(actor, target, new_role: str | None = None) -> bool:
    actor_role = get_active_role(actor)
    target_role = canonical_role(getattr(target, 'role', None))
    if actor_role == RoleChoices.OWNER:
        return True
    if actor_role == RoleChoices.CURATOR:
        if target_role == RoleChoices.OWNER:
            return False
        if new_role and canonical_role(new_role) == RoleChoices.OWNER:
            return False
        return True
    return False


def can_payout(actor) -> bool:
    return get_active_role(actor) in (RoleChoices.OWNER, RoleChoices.CURATOR)


def can_edit_curriculum(actor, group_id: str | None = None) -> bool:
    role = get_active_role(actor)
    if role in (RoleChoices.OWNER, RoleChoices.CURATOR):
        return True
    if role == RoleChoices.SENIOR_MENTOR:
        gids = managed_group_ids(actor) or []
        return group_id is None or group_id in gids
    return False
