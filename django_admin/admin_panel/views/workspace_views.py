from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.api_utils import bounded_limit
from admin_panel.models import (
    MentorAccount,
    RoleChoices,
    StaffGroupAssignment,
    StudyGroup,
    Submission,
    SubmissionStatusChoices,
    User,
)
from admin_panel.serializers import ErrorResponseSerializer, MessageResponseSerializer, SubmissionSerializer
from admin_panel.services.rbac_service import (
    can_edit_curriculum,
    can_manage_user,
    filter_student_scoped_qs,
    get_active_role,
    is_active_staff,
    managed_group_ids,
    subordinate_mentor_ids,
)


class WorkspaceOverviewSerializer(serializers.Serializer):
    activeRole = serializers.CharField()
    groupsCount = serializers.IntegerField()
    mentorsCount = serializers.IntegerField()
    pendingSubmissionsCount = serializers.IntegerField()
    totalMentorBalance = serializers.IntegerField()


class WorkspaceGroupSerializer(serializers.ModelSerializer):
    studentsCount = serializers.IntegerField(source='students_count', read_only=True)

    class Meta:
        model = StudyGroup
        fields = ('id', 'name', 'month', 'is_active', 'studentsCount', 'created_at')
        read_only_fields = ('id', 'created_at', 'studentsCount')


class WorkspaceGroupAssignSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=64, required=False)
    month = serializers.IntegerField(min_value=1, max_value=24, required=False)
    is_active = serializers.BooleanField(required=False)
    assignUserId = serializers.CharField(required=False)
    assignRole = serializers.ChoiceField(choices=RoleChoices.choices, required=False)


class WorkspaceMentorSerializer(serializers.Serializer):
    id = serializers.CharField()
    login = serializers.CharField()
    name = serializers.CharField(allow_null=True)
    role = serializers.CharField()
    seniorMentorId = serializers.CharField(allow_null=True)
    balance = serializers.IntegerField()
    qrToken = serializers.CharField(allow_null=True)


class WorkspaceOverviewView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = WorkspaceOverviewSerializer

    @extend_schema(operation_id='workspace_overview', summary='Сводка рабочего пространства по роли', responses={200: WorkspaceOverviewSerializer, 403: ErrorResponseSerializer})
    def get(self, request):
        if not is_active_staff(request.user):
            return Response({'message': 'Staff privileges required'}, status=403)
        gids = managed_group_ids(request.user)
        groups_qs = StudyGroup.objects.all() if gids is None else StudyGroup.objects.filter(id__in=gids)
        mids = subordinate_mentor_ids(request.user)
        sub_qs = filter_student_scoped_qs(
            Submission.objects.filter(status__in=[SubmissionStatusChoices.SENT, SubmissionStatusChoices.IN_REVIEW]),
            request.user,
            user_prefix='user',
        )
        total_bal = sum(MentorAccount.objects.filter(mentor_id__in=mids).values_list('balance', flat=True))
        return Response({
            'activeRole': get_active_role(request.user),
            'groupsCount': groups_qs.count(),
            'mentorsCount': len(mids),
            'pendingSubmissionsCount': sub_qs.count(),
            'totalMentorBalance': total_bal,
        })


class WorkspaceGroupsView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = WorkspaceGroupSerializer

    @extend_schema(operation_id='workspace_groups_list', summary='Группы в зоне доступа роли', responses={200: WorkspaceGroupSerializer(many=True), 403: ErrorResponseSerializer})
    def get(self, request):
        if not is_active_staff(request.user):
            return Response({'message': 'Staff privileges required'}, status=403)
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        gids = managed_group_ids(request.user)
        qs = StudyGroup.objects.all() if gids is None else StudyGroup.objects.filter(id__in=gids)
        return Response(WorkspaceGroupSerializer(qs[:limit], many=True).data)

    @extend_schema(operation_id='workspace_groups_create', summary='Создать учебную группу (OWNER/CURATOR)', request=WorkspaceGroupSerializer, responses={201: WorkspaceGroupSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request):
        if get_active_role(request.user) not in (RoleChoices.OWNER, RoleChoices.CURATOR):
            return Response({'message': 'Curator or Owner required'}, status=403)
        ser = WorkspaceGroupSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        grp = ser.save()
        return Response(WorkspaceGroupSerializer(grp).data, status=status.HTTP_201_CREATED)


class WorkspaceGroupDetailView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = WorkspaceGroupAssignSerializer

    @extend_schema(operation_id='workspace_group_update', summary='Обновить группу или назначить сотрудника', request=WorkspaceGroupAssignSerializer, responses={200: WorkspaceGroupSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    @transaction.atomic
    def patch(self, request, id: str):
        grp = StudyGroup.objects.filter(id=id).first()
        if not grp:
            return Response({'message': 'Group not found'}, status=404)
        if not can_edit_curriculum(request.user, grp.id):
            return Response({'message': 'Forbidden'}, status=403)
        ser = WorkspaceGroupAssignSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        data = ser.validated_data
        if 'name' in data:
            grp.name = data['name']
        if 'month' in data:
            grp.month = data['month']
        if 'is_active' in data:
            grp.is_active = data['is_active']
        grp.save()
        if data.get('assignUserId') or data.get('assignRole'):
            if get_active_role(request.user) not in (RoleChoices.OWNER, RoleChoices.CURATOR):
                return Response({'message': 'Curator or Owner required to assign staff'}, status=403)
            if data.get('assignUserId'):
                target = User.objects.filter(pk=data['assignUserId']).first()
                if not target:
                    return Response({'message': 'User not found'}, status=404)
                assign_role = data.get('assignRole') or target.role
                if not can_manage_user(request.user, target, new_role=assign_role):
                    return Response({'message': 'Forbidden role assignment'}, status=403)
                StaffGroupAssignment.objects.get_or_create(
                    user=target,
                    group=grp,
                    role=assign_role,
                )
        return Response(WorkspaceGroupSerializer(grp).data)

    @extend_schema(operation_id='workspace_group_delete', summary='Удалить группу (OWNER)', responses={200: MessageResponseSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    @transaction.atomic
    def delete(self, request, id: str):
        if get_active_role(request.user) != RoleChoices.OWNER:
            return Response({'message': 'Owner privileges required'}, status=403)
        grp = StudyGroup.objects.filter(id=id).first()
        if not grp:
            return Response({'message': 'Group not found'}, status=404)
        grp.delete()
        return Response({'message': 'Deleted'})


class WorkspaceMentorsView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = WorkspaceMentorSerializer

    @extend_schema(operation_id='workspace_mentors_list', summary='Список менторов в зоне доступа роли', responses={200: WorkspaceMentorSerializer(many=True), 403: ErrorResponseSerializer})
    def get(self, request):
        if not is_active_staff(request.user):
            return Response({'message': 'Staff privileges required'}, status=403)
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        mids = subordinate_mentor_ids(request.user)
        mentors = User.objects.filter(pk__in=mids).order_by('name', 'login')[:limit]
        accounts = {a.mentor_id: a for a in MentorAccount.objects.filter(mentor_id__in=mids)}
        out = []
        for m in mentors:
            acc = accounts.get(m.pk)
            out.append({
                'id': m.pk,
                'login': m.login,
                'name': m.name,
                'role': m.role,
                'seniorMentorId': m.senior_mentor_id,
                'balance': acc.balance if acc else 0,
                'qrToken': acc.qr_token if acc else None,
            })
        return Response(out)


class WorkspaceSubmissionsView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = SubmissionSerializer

    @extend_schema(
        operation_id='workspace_submissions_list',
        summary='Очередь ДЗ в зоне доступа роли',
        parameters=[OpenApiParameter(name='status', type=str, required=False)],
        responses={200: SubmissionSerializer(many=True), 403: ErrorResponseSerializer},
    )
    def get(self, request):
        if not is_active_staff(request.user):
            return Response({'message': 'Staff privileges required'}, status=403)
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        qs = filter_student_scoped_qs(
            Submission.objects.select_related('user', 'task').order_by('-created_at'),
            request.user,
            user_prefix='user',
        )
        st = (request.query_params.get('status') or '').strip().upper()
        if st:
            qs = qs.filter(status=st)
        return Response(SubmissionSerializer(qs[:limit], many=True, context={'request': request}).data)
