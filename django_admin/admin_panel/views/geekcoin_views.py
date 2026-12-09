from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.api_utils import bounded_limit
from admin_panel.models import GeekCoinTransaction, MentorAccount, RoleChoices, User
from admin_panel.serializers import ErrorResponseSerializer
from admin_panel.services.geekcoin_service import (
    ALLOWED_NOMINALS,
    GeekCoinError,
    current_year_month,
    ensure_mentor_account,
    get_or_create_student_allowance,
    payout_mentor_account,
    transfer_geekcoins,
)
from admin_panel.services.rbac_service import get_active_role, is_active_staff, subordinate_mentor_ids


class StudentGeekCoinAllowanceSerializer(serializers.Serializer):
    yearMonth = serializers.CharField()
    transfersLimit = serializers.IntegerField()
    transfersUsed = serializers.IntegerField()
    remainingTransfers = serializers.IntegerField()
    nominalAmount = serializers.IntegerField()
    allowedNominals = serializers.ListField(child=serializers.IntegerField())
    expiresNote = serializers.CharField()


class GeekCoinTxSerializer(serializers.ModelSerializer):
    txType = serializers.CharField(source='tx_type')
    fromUserId = serializers.CharField(source='from_user_id', allow_null=True)
    performedById = serializers.CharField(source='performed_by_id', allow_null=True)
    helpRequestId = serializers.CharField(source='help_request_id', allow_null=True)
    yearMonth = serializers.CharField(source='year_month')
    createdAt = serializers.DateTimeField(source='created_at')

    class Meta:
        model = GeekCoinTransaction
        fields = ('id', 'txType', 'amount', 'fromUserId', 'performedById', 'helpRequestId', 'yearMonth', 'comment', 'createdAt')


class MentorAccountSummarySerializer(serializers.Serializer):
    mentorId = serializers.CharField()
    mentorLogin = serializers.CharField()
    mentorName = serializers.CharField(allow_null=True)
    qrToken = serializers.CharField()
    balance = serializers.IntegerField()
    totalEarned = serializers.IntegerField()
    totalPaidOut = serializers.IntegerField()


class MentorAccountResponseSerializer(serializers.Serializer):
    account = MentorAccountSummarySerializer()
    transactions = GeekCoinTxSerializer(many=True)
    subordinateAccounts = MentorAccountSummarySerializer(many=True)


class GeekCoinTransferRequestSerializer(serializers.Serializer):
    qrToken = serializers.CharField(required=False, allow_blank=True)
    mentorId = serializers.CharField(required=False, allow_blank=True)
    helpRequestId = serializers.CharField(required=False, allow_blank=True)
    amount = serializers.IntegerField(required=False, min_value=1)
    idempotencyKey = serializers.CharField(required=False, allow_blank=True, max_length=128)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=500)

    def validate(self, attrs):
        raw = self.initial_data if isinstance(self.initial_data, dict) else {}
        if 'amount' in raw and raw.get('amount') is not None:
            val = raw.get('amount')
            if isinstance(val, (bool, float)):
                raise serializers.ValidationError({'amount': 'Сумма должна быть целым положительным числом.'})
        return attrs


class MentorPayoutRequestSerializer(serializers.Serializer):
    amount = serializers.IntegerField(required=False, min_value=1)
    payoutAll = serializers.BooleanField(required=False, default=False)
    comment = serializers.CharField(required=False, allow_blank=True, max_length=500)
    idempotencyKey = serializers.CharField(required=False, allow_blank=True, max_length=128)

    def validate(self, attrs):
        raw = self.initial_data if isinstance(self.initial_data, dict) else {}
        if 'amount' in raw and raw.get('amount') is not None:
            val = raw.get('amount')
            if isinstance(val, (bool, float)):
                raise serializers.ValidationError({'amount': 'Сумма выплаты должна быть целым положительным числом.'})
        return attrs


class MentorPayoutResponseSerializer(serializers.Serializer):
    transaction = GeekCoinTxSerializer()
    account = MentorAccountSummarySerializer()


def _serialize_account(acc: MentorAccount) -> dict:
    return {
        'mentorId': acc.mentor_id,
        'mentorLogin': acc.mentor.login,
        'mentorName': acc.mentor.name,
        'qrToken': acc.qr_token,
        'balance': acc.balance,
        'totalEarned': acc.total_earned,
        'totalPaidOut': acc.total_paid_out,
    }


class StudentCurrentGeekCoinView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = StudentGeekCoinAllowanceSerializer

    @extend_schema(operation_id='geekcoin_student_current', summary='Текущий месячный лимит Гиккоинов ученика', responses={200: StudentGeekCoinAllowanceSerializer})
    def get(self, request):
        ym = current_year_month()
        allowance = get_or_create_student_allowance(request.user, ym)
        remaining = max(0, allowance.transfers_limit - allowance.transfers_used)
        return Response({
            'yearMonth': ym,
            'transfersLimit': allowance.transfers_limit,
            'transfersUsed': allowance.transfers_used,
            'remainingTransfers': remaining,
            'nominalAmount': allowance.nominal_amount,
            'allowedNominals': list(ALLOWED_NOMINALS),
            'expiresNote': 'Неиспользованные GeekCoins сгорают при переходе на следующий месяц.',
        })


class MentorAccountView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = MentorAccountResponseSerializer

    @extend_schema(operation_id='geekcoin_mentor_account', summary='Лицевой счёт, QR-токен и история операций ментора', responses={200: MentorAccountResponseSerializer, 403: ErrorResponseSerializer})
    def get(self, request):
        if not is_active_staff(request.user):
            return Response({'message': 'Staff privileges required'}, status=403)
        limit, err = bounded_limit(request, default=50)
        if err:
            return Response({'message': err}, status=400)
        own = ensure_mentor_account(request.user)
        txs = (
            GeekCoinTransaction.objects.filter(mentor_account=own)
            .select_related('from_user', 'performed_by', 'help_request')
            .order_by('-created_at')[:limit]
        )

        sub_accounts = []
        role = get_active_role(request.user)
        if role in (RoleChoices.SENIOR_MENTOR, RoleChoices.CURATOR, RoleChoices.OWNER):
            mids = subordinate_mentor_ids(request.user)
            sub_mentors = list(User.objects.filter(pk__in=mids).exclude(pk=request.user.pk))
            existing_map = {
                acc.mentor_id: acc
                for acc in MentorAccount.objects.filter(mentor_id__in=[m.pk for m in sub_mentors]).select_related('mentor')
            }
            for m in sub_mentors:
                acc = existing_map.get(m.pk) or ensure_mentor_account(m)
                sub_accounts.append(_serialize_account(acc))

        return Response({
            'account': _serialize_account(own),
            'transactions': GeekCoinTxSerializer(txs, many=True).data,
            'subordinateAccounts': sub_accounts,
        })


class GeekCoinTransferView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = GeekCoinTransferRequestSerializer

    @extend_schema(operation_id='geekcoin_transfer', summary='Перевод Гиккоинов ментору по QR-токену или запросу помощи', request=GeekCoinTransferRequestSerializer, responses={201: GeekCoinTxSerializer, 400: ErrorResponseSerializer, 404: ErrorResponseSerializer, 409: ErrorResponseSerializer})
    def post(self, request):
        ser = GeekCoinTransferRequestSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        try:
            tx = transfer_geekcoins(
                request.user,
                qr_token=d.get('qrToken') or None,
                mentor_id=d.get('mentorId') or None,
                help_request_id=d.get('helpRequestId') or None,
                amount=d.get('amount'),
                idempotency_key=d.get('idempotencyKey') or None,
                comment=d.get('comment', ''),
            )
        except GeekCoinError as exc:
            return Response({'message': exc.message}, status=exc.status_code)
        return Response(GeekCoinTxSerializer(tx).data, status=status.HTTP_201_CREATED)


class MentorPayoutView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = MentorPayoutRequestSerializer

    @extend_schema(operation_id='geekcoin_mentor_payout', summary='Выплата с лицевого счёта ментора (OWNER/CURATOR)', request=MentorPayoutRequestSerializer, responses={200: MentorPayoutResponseSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    def post(self, request, mentor_id: str):
        ser = MentorPayoutRequestSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        try:
            tx = payout_mentor_account(
                request.user,
                mentor_id,
                amount=d.get('amount'),
                payout_all=d.get('payoutAll', False),
                comment=d.get('comment', ''),
                idempotency_key=d.get('idempotencyKey') or None,
            )
        except GeekCoinError as exc:
            return Response({'message': exc.message}, status=exc.status_code)
        tx.mentor_account.refresh_from_db()
        return Response({
            'transaction': GeekCoinTxSerializer(tx).data,
            'account': _serialize_account(tx.mentor_account),
        })
