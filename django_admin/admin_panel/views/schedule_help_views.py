import secrets
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.api_utils import bounded_limit, validate_safe_url
from admin_panel.models import (
    AttendanceRecord,
    AttendanceStatus,
    HelpRequest,
    HelpRequestStatus,
    ScheduleSession,
    StudyGroup,
)
from admin_panel.serializers import ErrorResponseSerializer, MessageResponseSerializer
from admin_panel.services.geekcoin_service import ALLOWED_NOMINALS, GeekCoinError, transfer_geekcoins
from admin_panel.services.group_service import normalize_group_number
from admin_panel.services.rbac_service import (
    can_access_student,
    can_edit_curriculum,
    filter_student_scoped_qs,
    is_active_staff,
    managed_group_ids,
)


class ScheduleSessionSerializer(serializers.ModelSerializer):
    groupId = serializers.CharField(source='group_id')
    lessonId = serializers.CharField(source='lesson_id', allow_null=True, required=False)
    lessonNumber = serializers.IntegerField(source='lesson_number')
    startsAt = serializers.DateTimeField(source='starts_at')
    endsAt = serializers.DateTimeField(source='ends_at', allow_null=True, required=False)
    lessonType = serializers.CharField(source='lesson_type')
    streamUrl = serializers.CharField(source='stream_url', allow_blank=True, required=False)
    qrToken = serializers.CharField(source='qr_token', read_only=True)
    qrExpiresAt = serializers.DateTimeField(source='qr_expires_at', allow_null=True, required=False)

    class Meta:
        model = ScheduleSession
        fields = (
            'id', 'groupId', 'lessonId', 'title', 'month', 'lessonNumber',
            'startsAt', 'endsAt', 'room', 'floor', 'lessonType', 'streamUrl',
            'qrToken', 'qrExpiresAt', 'created_at',
        )
        read_only_fields = ('id', 'qrToken', 'created_at')

    def validate_streamUrl(self, value):
        if not value or not value.strip():
            return ''
        try:
            return validate_safe_url(value, allow_media_path=False, max_length=500)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message)


class ScheduleListResponseSerializer(serializers.Serializer):
    sessions = ScheduleSessionSerializer(many=True)
    nextLesson = ScheduleSessionSerializer(allow_null=True)


class ScheduleQrCheckinSerializer(serializers.Serializer):
    qrToken = serializers.CharField()


class ScheduleQrCheckinResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
    sessionId = serializers.CharField()
    month = serializers.IntegerField()
    lessonNumber = serializers.IntegerField()


class HelpRequestSerializer(serializers.ModelSerializer):
    studentId = serializers.CharField(source='student_id', read_only=True)
    mentorId = serializers.CharField(source='mentor_id', allow_null=True, required=False)
    groupId = serializers.CharField(source='group_id', allow_null=True, required=False)
    taskId = serializers.CharField(source='task_id', allow_null=True, required=False)
    lessonId = serializers.CharField(source='lesson_id', allow_null=True, required=False)
    rewardAmount = serializers.IntegerField(source='reward_amount', default=200)
    geekcoinTxId = serializers.CharField(source='geekcoin_tx_id', read_only=True, allow_null=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    resolvedAt = serializers.DateTimeField(source='resolved_at', read_only=True, allow_null=True)

    class Meta:
        model = HelpRequest
        fields = (
            'id', 'studentId', 'mentorId', 'groupId', 'taskId', 'lessonId',
            'title', 'description', 'status', 'rewardAmount', 'geekcoinTxId',
            'createdAt', 'resolvedAt',
        )
        read_only_fields = ('id', 'studentId', 'status', 'geekcoinTxId', 'createdAt', 'resolvedAt')

    def validate_rewardAmount(self, value):
        raw = self.initial_data.get('rewardAmount') if isinstance(self.initial_data, dict) else value
        if isinstance(raw, (bool, float)) or value not in ALLOWED_NOMINALS:
            raise serializers.ValidationError(f'Допустимые номиналы: {", ".join(map(str, ALLOWED_NOMINALS))}.')
        return value


class HelpRequestResolveSerializer(serializers.Serializer):
    payGeekCoins = serializers.BooleanField(required=False, default=True)
    amount = serializers.IntegerField(required=False, min_value=1)
    idempotencyKey = serializers.CharField(required=False, allow_blank=True, max_length=128)

    def validate(self, attrs):
        raw = self.initial_data if isinstance(self.initial_data, dict) else {}
        if 'amount' in raw and raw.get('amount') is not None:
            if isinstance(raw.get('amount'), (bool, float)):
                raise serializers.ValidationError({'amount': 'Сумма должна быть целым положительным числом.'})
        return attrs


class ScheduleListView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = ScheduleSessionSerializer

    @extend_schema(
        operation_id='schedule_list',
        summary='Расписание занятий и ближайшее занятие для таймера',
        parameters=[OpenApiParameter(name='groupId', type=str, required=False)],
        responses={200: ScheduleListResponseSerializer},
    )
    def get(self, request):
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        qs = ScheduleSession.objects.all()
        req_group = request.query_params.get('groupId')
        if is_active_staff(request.user):
            gids = managed_group_ids(request.user)
            if gids is not None:
                qs = qs.filter(group_id__in=gids)
            if req_group:
                qs = qs.filter(group_id=req_group)
        else:
            if request.user.study_group_id:
                qs = qs.filter(group_id=request.user.study_group_id)
            else:
                qs = qs.none()
        sessions = list(qs.order_by('starts_at')[:limit])
        now = timezone.now()
        nxt = next((s for s in sessions if s.starts_at >= now), None)
        return Response({
            'sessions': ScheduleSessionSerializer(sessions, many=True).data,
            'nextLesson': ScheduleSessionSerializer(nxt).data if nxt else None,
        })

    @extend_schema(operation_id='schedule_create', summary='Создать занятие в расписании', request=ScheduleSessionSerializer, responses={201: ScheduleSessionSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request):
        if not can_edit_curriculum(request.user):
            return Response({'message': 'Forbidden'}, status=403)
        ser = ScheduleSessionSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        grp = StudyGroup.objects.filter(pk=d['group_id']).first()
        if not grp or not can_edit_curriculum(request.user, grp.id):
            return Response({'message': 'Group not found or forbidden'}, status=403)
        obj = ScheduleSession.objects.create(
            group=grp,
            lesson_id=d.get('lesson_id'),
            title=d['title'],
            month=d['month'],
            lesson_number=d['lesson_number'],
            starts_at=d['starts_at'],
            ends_at=d.get('ends_at'),
            room=d.get('room', ''),
            floor=d.get('floor', ''),
            lesson_type=d['lesson_type'],
            stream_url=d.get('stream_url', ''),
            qr_token=f'SCH-{secrets.token_urlsafe(16)}',
            qr_expires_at=d.get('qr_expires_at'),
            created_by=request.user,
        )
        return Response(ScheduleSessionSerializer(obj).data, status=status.HTTP_201_CREATED)


class ScheduleDetailView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = ScheduleSessionSerializer

    @extend_schema(operation_id='schedule_update', summary='Обновить занятие', request=ScheduleSessionSerializer, responses={200: ScheduleSessionSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    @transaction.atomic
    def patch(self, request, id: str):
        obj = ScheduleSession.objects.filter(pk=id).first()
        if not obj:
            return Response({'message': 'Not found'}, status=404)
        if not can_edit_curriculum(request.user, obj.group_id):
            return Response({'message': 'Forbidden'}, status=403)
        ser = ScheduleSessionSerializer(obj, data=request.data, partial=True)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        ser.save()
        return Response(ser.data)

    @extend_schema(operation_id='schedule_delete', summary='Удалить занятие', responses={200: MessageResponseSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    @transaction.atomic
    def delete(self, request, id: str):
        obj = ScheduleSession.objects.filter(pk=id).first()
        if not obj:
            return Response({'message': 'Not found'}, status=404)
        if not can_edit_curriculum(request.user, obj.group_id):
            return Response({'message': 'Forbidden'}, status=403)
        obj.delete()
        return Response({'message': 'Deleted'})


class ScheduleQrCheckinView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = ScheduleQrCheckinSerializer

    @extend_schema(operation_id='schedule_qr_checkin', summary='Отметка посещаемости студентом по QR занятия', request=ScheduleQrCheckinSerializer, responses={200: ScheduleQrCheckinResponseSerializer, 400: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request):
        ser = ScheduleQrCheckinSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        session = ScheduleSession.objects.select_related('group').filter(qr_token=ser.validated_data['qrToken'].strip()).first()
        if not session:
            return Response({'message': 'QR-код занятия не найден'}, status=404)
        if session.qr_expires_at and session.qr_expires_at < timezone.now():
            return Response({'message': 'Срок действия QR-кода истёк'}, status=400)
        user_g = normalize_group_number(request.user.group_number)
        sess_g = normalize_group_number(session.group.name if session.group_id else '')
        if request.user.study_group_id != session.group_id and (not user_g or not sess_g or user_g != sess_g):
            return Response({'message': 'Занятие относится к другой группе'}, status=403)
        att_status = AttendanceStatus.ONLINE if session.lesson_type == 'ONLINE' else AttendanceStatus.OFFLINE
        AttendanceRecord.objects.update_or_create(
            user=request.user,
            month=session.month,
            lesson_number=session.lesson_number,
            defaults={
                'group': session.group,
                'lesson': session.lesson,
                'schedule_session': session,
                'status': att_status,
                'marked_via_qr': True,
                'updated_at': timezone.now(),
            },
        )
        return Response({
            'message': 'Посещаемость отмечена',
            'sessionId': session.id,
            'month': session.month,
            'lessonNumber': session.lesson_number,
        })


class HelpRequestListView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = HelpRequestSerializer

    @extend_schema(operation_id='help_requests_list', summary='Список запросов помощи менторам', responses={200: HelpRequestSerializer(many=True)})
    def get(self, request):
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        if is_active_staff(request.user):
            qs = filter_student_scoped_qs(HelpRequest.objects.all(), request.user, user_prefix='student')
        else:
            qs = HelpRequest.objects.filter(student=request.user)
        return Response(HelpRequestSerializer(qs[:limit], many=True).data)

    @extend_schema(operation_id='help_requests_create', summary='Создать запрос помощи ментору', request=HelpRequestSerializer, responses={201: HelpRequestSerializer, 400: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request):
        ser = HelpRequestSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        target_group_id = d.get('group_id') if is_active_staff(request.user) else request.user.study_group_id
        obj = HelpRequest.objects.create(
            student=request.user,
            group_id=target_group_id or request.user.study_group_id,
            task_id=d.get('task_id'),
            lesson_id=d.get('lesson_id'),
            title=d['title'],
            description=d.get('description', ''),
            reward_amount=d.get('reward_amount', 200),
        )
        return Response(HelpRequestSerializer(obj).data, status=status.HTTP_201_CREATED)


class HelpRequestClaimView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = HelpRequestSerializer

    @extend_schema(operation_id='help_request_claim', summary='Взять запрос помощи в работу (ментор)', request=None, responses={200: HelpRequestSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer, 409: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request, id: str):
        if not is_active_staff(request.user):
            return Response({'message': 'Staff privileges required'}, status=403)
        hr = HelpRequest.objects.select_for_update().select_related('student').filter(pk=id).first()
        if not hr:
            return Response({'message': 'Not found'}, status=404)
        gids = managed_group_ids(request.user)
        if gids is not None and hr.group_id not in gids and not can_access_student(request.user, hr.student):
            return Response({'message': 'Forbidden'}, status=403)
        if hr.status != HelpRequestStatus.OPEN:
            return Response({'message': 'Help request already claimed or closed'}, status=409)
        hr.mentor = request.user
        hr.status = HelpRequestStatus.IN_PROGRESS
        hr.updated_at = timezone.now()
        hr.save(update_fields=['mentor', 'status', 'updated_at'])
        return Response(HelpRequestSerializer(hr).data)


class HelpRequestResolveView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = HelpRequestResolveSerializer

    @extend_schema(operation_id='help_request_resolve', summary='Закрыть запрос помощи с переводом Гиккоинов ментору', request=HelpRequestResolveSerializer, responses={200: HelpRequestSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request, id: str):
        hr = HelpRequest.objects.select_for_update().select_related('student').filter(pk=id).first()
        if not hr:
            return Response({'message': 'Not found'}, status=404)
        if hr.student_id != request.user.pk and (
            not is_active_staff(request.user) or not can_access_student(request.user, hr.student)
        ):
            return Response({'message': 'Forbidden'}, status=403)
        ser = HelpRequestResolveSerializer(data=request.data or {})
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        if d.get('payGeekCoins') and hr.mentor_id and hr.student_id == request.user.pk:
            try:
                transfer_geekcoins(
                    request.user,
                    help_request_id=hr.id,
                    amount=d['amount'] if d.get('amount') is not None else hr.reward_amount,
                    idempotency_key=d.get('idempotencyKey') or None,
                    comment=f'Помощь: {hr.title}',
                )
            except GeekCoinError as exc:
                return Response({'message': exc.message}, status=exc.status_code)
            hr.refresh_from_db()
        else:
            hr.status = HelpRequestStatus.RESOLVED
            hr.resolved_at = timezone.now()
            hr.updated_at = timezone.now()
            hr.save(update_fields=['status', 'resolved_at', 'updated_at'])
        return Response(HelpRequestSerializer(hr).data)
