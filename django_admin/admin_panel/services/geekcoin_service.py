import html
import secrets
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone

from admin_panel.models import (
    GeekCoinMonthAllowance,
    GeekCoinTransaction,
    GeekCoinTransactionType,
    HelpRequest,
    HelpRequestStatus,
    MentorAccount,
    Notification,
    RoleChoices,
    User,
)
from admin_panel.services.outbox_service import enqueue
from admin_panel.services.rbac_service import can_payout, canonical_role

BISHKEK_TZ = ZoneInfo('Asia/Bishkek')
ALLOWED_NOMINALS = (150, 200, 250, 300, 400)
DEFAULT_TRANSFERS_LIMIT = 4
DEFAULT_NOMINAL = 200


class GeekCoinError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def current_year_month() -> str:
    return timezone.now().astimezone(BISHKEK_TZ).strftime('%Y-%m')


def get_or_create_student_allowance(user: User, year_month: str | None = None) -> GeekCoinMonthAllowance:
    ym = year_month or current_year_month()
    try:
        with transaction.atomic():
            allowance, _ = GeekCoinMonthAllowance.objects.get_or_create(
                user=user,
                year_month=ym,
                defaults={'transfers_limit': DEFAULT_TRANSFERS_LIMIT, 'nominal_amount': DEFAULT_NOMINAL},
            )
            return allowance
    except IntegrityError:
        return GeekCoinMonthAllowance.objects.get(user=user, year_month=ym)


def ensure_mentor_account(user: User) -> MentorAccount:
    try:
        with transaction.atomic():
            acc, _ = MentorAccount.objects.get_or_create(
                mentor=user,
                defaults={'qr_token': f'GC-{secrets.token_urlsafe(18)}'},
            )
            return acc
    except IntegrityError:
        return MentorAccount.objects.get(mentor=user)


def _notify_user(user: User, kind: str, title: str, body: str, payload: dict | None = None):
    Notification.objects.create(
        user=user,
        kind=kind,
        title=title[:255],
        body=body,
        payload=payload or {},
    )
    if getattr(user, 'telegram_chat_id', None):
        safe_text = f"<b>{html.escape(title)}</b>\n{html.escape(body)}"
        enqueue(user.telegram_chat_id, safe_text)


@transaction.atomic
def transfer_geekcoins(
    student: User,
    *,
    qr_token: str | None = None,
    mentor_id: str | None = None,
    help_request_id: str | None = None,
    amount: int | None = None,
    idempotency_key: str | None = None,
    comment: str = '',
) -> GeekCoinTransaction:
    if idempotency_key:
        existing = GeekCoinTransaction.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            if existing.from_user_id != student.pk or existing.tx_type != GeekCoinTransactionType.TRANSFER_IN:
                raise GeekCoinError('Ключ идемпотентности уже используется другим запросом', 409)
            return existing

    mentor = None
    if qr_token:
        acc = MentorAccount.objects.select_related('mentor').filter(qr_token=qr_token.strip()).first()
        if not acc:
            raise GeekCoinError('QR-код ментора не найден', 404)
        mentor = acc.mentor
    elif mentor_id:
        mentor = User.objects.filter(pk=mentor_id, is_active=True).first()
    elif help_request_id:
        hr = HelpRequest.objects.select_related('mentor').filter(pk=help_request_id, student=student).first()
        if not hr:
            raise GeekCoinError('Запрос помощи не найден', 404)
        mentor = hr.mentor

    if not mentor or canonical_role(mentor.role) not in (
        RoleChoices.MENTOR, RoleChoices.SENIOR_MENTOR, RoleChoices.CURATOR, RoleChoices.OWNER
    ):
        raise GeekCoinError('Получатель должен быть ментором или сотрудником', 400)

    if mentor.pk == student.pk:
        raise GeekCoinError('Нельзя перевести Гиккоины самому себе', 400)

    # Lock both users in deterministic order to avoid deadlocks.
    list(User.objects.select_for_update().filter(pk__in=sorted([student.pk, mentor.pk])).order_by('pk'))

    ym = current_year_month()
    allowance = get_or_create_student_allowance(student, ym)
    allowance = GeekCoinMonthAllowance.objects.select_for_update().get(pk=allowance.pk)
    if allowance.transfers_used >= allowance.transfers_limit:
        raise GeekCoinError('Месячный лимит переводов Гиккоинов исчерпан', 400)

    if isinstance(amount, bool):
        raise GeekCoinError('Некорректный номинал перевода', 400)
    chosen_amount = int(amount) if amount is not None else allowance.nominal_amount
    if chosen_amount not in ALLOWED_NOMINALS:
        raise GeekCoinError(f'Допустимые номиналы: {", ".join(map(str, ALLOWED_NOMINALS))}', 400)

    hr_obj = None
    if help_request_id:
        hr_obj = HelpRequest.objects.select_for_update().filter(pk=help_request_id, student=student).first()
        if not hr_obj:
            raise GeekCoinError('Запрос помощи не найден', 404)
        if hr_obj.geekcoin_tx_id:
            raise GeekCoinError('Запрос помощи уже оплачен Гиккоинами', 409)

    account = ensure_mentor_account(mentor)
    account = MentorAccount.objects.select_for_update().get(pk=account.pk)

    try:
        with transaction.atomic():
            tx = GeekCoinTransaction.objects.create(
                tx_type=GeekCoinTransactionType.TRANSFER_IN,
                mentor_account=account,
                from_user=student,
                performed_by=student,
                help_request=hr_obj,
                amount=chosen_amount,
                year_month=ym,
                idempotency_key=idempotency_key or None,
                comment=(comment or '').strip()[:500],
            )
    except IntegrityError:
        if idempotency_key:
            existing = GeekCoinTransaction.objects.filter(idempotency_key=idempotency_key).first()
            if existing and existing.from_user_id == student.pk and existing.tx_type == GeekCoinTransactionType.TRANSFER_IN:
                return existing
            raise GeekCoinError('Ключ идемпотентности уже используется другим запросом', 409)
        raise

    allowance.transfers_used += 1
    allowance.updated_at = timezone.now()
    allowance.save(update_fields=['transfers_used', 'updated_at'])

    account.balance += chosen_amount
    account.total_earned += chosen_amount
    account.updated_at = timezone.now()
    account.save(update_fields=['balance', 'total_earned', 'updated_at'])

    if hr_obj:
        hr_obj.status = HelpRequestStatus.RESOLVED
        hr_obj.geekcoin_tx_id = tx.id
        hr_obj.resolved_at = timezone.now()
        hr_obj.updated_at = timezone.now()
        hr_obj.save(update_fields=['status', 'geekcoin_tx_id', 'resolved_at', 'updated_at'])

    sender_label = (student.name or student.login or '').strip()
    _notify_user(
        mentor,
        'GEEKCOIN_RECEIVED',
        f'Получено {chosen_amount} GeekCoins',
        f'Ученик {sender_label} перевёл вам {chosen_amount} GeekCoins. Баланс: {account.balance} GC.',
        {'txId': tx.id, 'amount': chosen_amount, 'balance': account.balance},
    )
    return tx


@transaction.atomic
def payout_mentor_account(
    actor: User,
    mentor_id: str,
    *,
    amount: int | None = None,
    payout_all: bool = False,
    comment: str = '',
    idempotency_key: str | None = None,
) -> GeekCoinTransaction:
    if not can_payout(actor):
        raise GeekCoinError('Выплата доступна только Руководителю (OWNER) и Куратору (CURATOR)', 403)

    if idempotency_key:
        existing = GeekCoinTransaction.objects.select_related('mentor_account').filter(idempotency_key=idempotency_key).first()
        if existing:
            if (
                existing.performed_by_id != actor.pk
                or existing.mentor_account.mentor_id != mentor_id
                or existing.tx_type != GeekCoinTransactionType.PAYOUT
            ):
                raise GeekCoinError('Ключ идемпотентности уже используется другим запросом', 409)
            return existing

    mentor = User.objects.select_for_update().filter(pk=mentor_id).first()
    if not mentor:
        raise GeekCoinError('Ментор не найден', 404)

    account = ensure_mentor_account(mentor)
    account = MentorAccount.objects.select_for_update().get(pk=account.pk)

    if payout_all:
        payout_amount = account.balance
    else:
        if amount is None or isinstance(amount, bool) or int(amount) <= 0:
            raise GeekCoinError('Укажите положительную сумму выплаты или payoutAll=true', 400)
        payout_amount = int(amount)

    if payout_amount <= 0:
        raise GeekCoinError('На лицевом счёте нет средств для выплаты', 400)
    if payout_amount > account.balance:
        raise GeekCoinError(f'Недостаточно средств на лицевом счёте (баланс: {account.balance})', 400)

    account.balance -= payout_amount
    account.total_paid_out += payout_amount
    account.updated_at = timezone.now()
    account.save(update_fields=['balance', 'total_paid_out', 'updated_at'])

    tx = GeekCoinTransaction.objects.create(
        tx_type=GeekCoinTransactionType.PAYOUT,
        mentor_account=account,
        from_user=None,
        performed_by=actor,
        amount=payout_amount,
        year_month=current_year_month(),
        idempotency_key=idempotency_key or None,
        comment=(comment or '').strip()[:500],
    )

    actor_label = (actor.name or actor.login or '').strip()
    note_comment = f' Комментарий: {tx.comment}' if tx.comment else ''
    _notify_user(
        mentor,
        'GEEKCOIN_PAYOUT',
        f'Выплата с лицевого счёта: {payout_amount} GeekCoins',
        f'Сотрудник {actor_label} оформил выплату {payout_amount} GC. Остаток: {account.balance} GC.{note_comment}',
        {'txId': tx.id, 'amount': payout_amount, 'balance': account.balance},
    )
    return tx
