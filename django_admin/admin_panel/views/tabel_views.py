from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.models import (
    AttendanceRecord,
    AttendanceStatus,
    ControlWorkScore,
    DiscountRegulation,
    RoleChoices,
    StandUpScore,
    User,
)
from admin_panel.serializers import ErrorResponseSerializer, MessageResponseSerializer
from admin_panel.services.rbac_service import can_access_student, get_active_role, is_active_staff
from admin_panel.services.tabel_service import compute_student_tabel, ensure_default_discount_regulations


class TabelMonthSerializer(serializers.Serializer):
    month = serializers.IntegerField()
    attendance = serializers.DictField()
    homework = serializers.DictField()
    controlWorks = serializers.DictField()
    discountSom = serializers.IntegerField()


class TabelResponseSerializer(serializers.Serializer):
    studentId = serializers.CharField()
    months = TabelMonthSerializer(many=True)


class AttendanceSetSerializer(serializers.Serializer):
    userId = serializers.CharField()
    month = serializers.IntegerField(min_value=1, max_value=24)
    lessonNumber = serializers.IntegerField(min_value=1, max_value=12)
    status = serializers.ChoiceField(choices=AttendanceStatus.choices)


class StandUpSetSerializer(serializers.Serializer):
    userId = serializers.CharField()
    month = serializers.IntegerField(min_value=1, max_value=24)
    score = serializers.IntegerField(min_value=0, max_value=20)


class ControlWorkSetSerializer(serializers.Serializer):
    userId = serializers.CharField()
    month = serializers.IntegerField(min_value=1, max_value=24)
    workNumber = serializers.IntegerField(min_value=1, max_value=2)
    score = serializers.IntegerField(min_value=0, max_value=100)
    comment = serializers.CharField(required=False, allow_blank=True, default='')


class DiscountRegulationSerializer(serializers.ModelSerializer):
    amountSom = serializers.IntegerField(source='amount_som', min_value=0)
    minHwPoint = serializers.IntegerField(source='min_hw_point', min_value=0)
    maxHwPoint = serializers.IntegerField(source='max_hw_point', min_value=0)
    minTestPoint = serializers.IntegerField(source='min_test_point', min_value=0)
    maxTestPoint = serializers.IntegerField(source='max_test_point', min_value=0)
    minAttendanceCount = serializers.IntegerField(source='min_attendance_count', min_value=0)
    isActive = serializers.BooleanField(source='is_active', default=True)

    class Meta:
        model = DiscountRegulation
        fields = ('id', 'amountSom', 'minHwPoint', 'maxHwPoint', 'minTestPoint', 'maxTestPoint', 'minAttendanceCount', 'isActive', 'order')
        read_only_fields = ('id',)


def _resolve_target_student(request, user_id: str | None) -> tuple[User | None, Response | None]:
    if not user_id or user_id == request.user.pk:
        return request.user, None
    if not is_active_staff(request.user):
        return None, Response({'message': 'Forbidden'}, status=403)
    target = User.objects.filter(pk=user_id).first()
    if not target:
        return None, Response({'message': 'Student not found'}, status=404)
    if not can_access_student(request.user, target):
        return None, Response({'message': 'Student outside your groups'}, status=403)
    return target, None


class TabelView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = TabelResponseSerializer

    @extend_schema(
        operation_id='tabel_retrieve',
        summary='Табель успеваемости: посещаемость, ДЗ, StandUp, контрольные и скидка',
        parameters=[
            OpenApiParameter(name='studentId', type=str, required=False),
            OpenApiParameter(name='month', type=int, required=False),
        ],
        responses={200: TabelResponseSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer},
    )
    def get(self, request):
        target, err = _resolve_target_student(request, request.query_params.get('studentId'))
        if err:
            return err
        raw_month = request.query_params.get('month')
        months = None
        if raw_month:
            try:
                m = int(raw_month)
                if 1 <= m <= 24:
                    months = [m]
            except ValueError:
                return Response({'message': 'Invalid month'}, status=400)
        return Response({'studentId': target.pk, 'months': compute_student_tabel(target, months)})


class TabelAttendanceView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = AttendanceSetSerializer

    @extend_schema(operation_id='tabel_attendance_set', summary='Выставить посещаемость ученика', request=AttendanceSetSerializer, responses={200: MessageResponseSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request):
        if not is_active_staff(request.user):
            return Response({'message': 'Staff privileges required'}, status=403)
        ser = AttendanceSetSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        target, err = _resolve_target_student(request, d['userId'])
        if err:
            return err
        AttendanceRecord.objects.update_or_create(
            user=target,
            month=d['month'],
            lesson_number=d['lessonNumber'],
            defaults={
                'group': target.study_group,
                'status': d['status'],
                'marked_by': request.user,
                'updated_at': timezone.now(),
            },
        )
        return Response({'message': 'Attendance updated'})


class TabelStandUpView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = StandUpSetSerializer

    @extend_schema(operation_id='tabel_standup_set', summary='Выставить баллы StandUp за месяц', request=StandUpSetSerializer, responses={200: MessageResponseSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request):
        if not is_active_staff(request.user):
            return Response({'message': 'Staff privileges required'}, status=403)
        ser = StandUpSetSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        target, err = _resolve_target_student(request, d['userId'])
        if err:
            return err
        StandUpScore.objects.update_or_create(
            user=target,
            month=d['month'],
            defaults={'score': d['score'], 'updated_by': request.user, 'updated_at': timezone.now()},
        )
        return Response({'message': 'StandUp score updated'})


class TabelControlWorksView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = ControlWorkSetSerializer

    @extend_schema(operation_id='tabel_control_work_set', summary='Выставить балл и комментарий за контрольную работу (№1 или №2)', request=ControlWorkSetSerializer, responses={200: MessageResponseSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request):
        if not is_active_staff(request.user):
            return Response({'message': 'Staff privileges required'}, status=403)
        ser = ControlWorkSetSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        target, err = _resolve_target_student(request, d['userId'])
        if err:
            return err
        ControlWorkScore.objects.update_or_create(
            user=target,
            month=d['month'],
            work_number=d['workNumber'],
            defaults={
                'score': d['score'],
                'comment': d.get('comment', ''),
                'graded_by': request.user,
                'updated_at': timezone.now(),
            },
        )
        return Response({'message': 'Control work score updated'})


class DiscountRegulationListView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = DiscountRegulationSerializer

    @extend_schema(operation_id='discount_regulation_list', summary='Регламент скидок (6 тиров)', responses={200: DiscountRegulationSerializer(many=True)})
    def get(self, request):
        rules = ensure_default_discount_regulations()
        return Response(DiscountRegulationSerializer(rules, many=True).data)

    @extend_schema(operation_id='discount_regulation_create', summary='Добавить правило скидки (OWNER/CURATOR)', request=DiscountRegulationSerializer, responses={201: DiscountRegulationSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer})
    def post(self, request):
        if get_active_role(request.user) not in (RoleChoices.OWNER, RoleChoices.CURATOR):
            return Response({'message': 'Curator or Owner required'}, status=403)
        ser = DiscountRegulationSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        rule = ser.save()
        return Response(DiscountRegulationSerializer(rule).data, status=status.HTTP_201_CREATED)


class DiscountRegulationDetailView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = DiscountRegulationSerializer

    @extend_schema(operation_id='discount_regulation_update', summary='Обновить правило скидки (OWNER/CURATOR)', request=DiscountRegulationSerializer, responses={200: DiscountRegulationSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    def patch(self, request, id: str):
        if get_active_role(request.user) not in (RoleChoices.OWNER, RoleChoices.CURATOR):
            return Response({'message': 'Curator or Owner required'}, status=403)
        rule = DiscountRegulation.objects.filter(id=id).first()
        if not rule:
            return Response({'message': 'Not found'}, status=404)
        ser = DiscountRegulationSerializer(rule, data=request.data, partial=True)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        ser.save()
        return Response(ser.data)

    @extend_schema(operation_id='discount_regulation_delete', summary='Удалить правило скидки (OWNER/CURATOR)', responses={200: MessageResponseSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    def delete(self, request, id: str):
        if get_active_role(request.user) not in (RoleChoices.OWNER, RoleChoices.CURATOR):
            return Response({'message': 'Curator or Owner required'}, status=403)
        rule = DiscountRegulation.objects.filter(id=id).first()
        if not rule:
            return Response({'message': 'Not found'}, status=404)
        rule.delete()
        return Response({'message': 'Deleted'})
