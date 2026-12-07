from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.models import LessonCompletion, SkillStatus, SkillStatusOverride, SubmissionStatusChoices, User
from admin_panel.serializers import MessageResponseSerializer
from admin_panel.services.learning_service import roadmap_branches, roadmap_months, visible_lessons


class RoadmapTaskSerializer(serializers.Serializer):
    id = serializers.CharField()
    title = serializers.CharField()
    topic = serializers.CharField()
    isBonus = serializers.BooleanField()
    submissionStatus = serializers.ChoiceField(choices=SubmissionStatusChoices.values, allow_null=True)


class RoadmapNodeSerializer(serializers.Serializer):
    lessonId = serializers.CharField()
    title = serializers.CharField()
    badge = serializers.CharField(allow_blank=True)
    order = serializers.IntegerField()
    status = serializers.ChoiceField(choices=SkillStatus.values)
    progress = serializers.IntegerField(min_value=0, max_value=100)
    canMarkComplete = serializers.BooleanField()
    tasks = RoadmapTaskSerializer(many=True)


class RoadmapBranchSerializer(serializers.Serializer):
    name = serializers.CharField()
    nodes = RoadmapNodeSerializer(many=True)


class RoadmapSerializer(serializers.Serializer):
    month = serializers.IntegerField()
    activeMonth = serializers.IntegerField()
    availableMonths = serializers.ListField(child=serializers.IntegerField())
    branches = RoadmapBranchSerializer(many=True)


class RoadmapView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        summary='Карта навыков по месяцам',
        parameters=[OpenApiParameter('month', int, description='Один из доступных месяцев обучения')],
        responses={200: RoadmapSerializer, 400: MessageResponseSerializer},
    )
    def get(self, request):
        user = request.user
        months = roadmap_months(visible_lessons(user))
        current = max(1, user.current_month or 1)
        active = current if current in months or not months else months[-1]
        if 'month' in request.query_params:
            selected = next((month for month in months if str(month) == request.query_params['month']), None)
            if selected is None:
                return Response({'message': 'Месяц обучения недоступен.'}, status=400)
            active = selected
        return Response({
            'month': active, 'activeMonth': active, 'availableMonths': months,
            'branches': roadmap_branches(user, active) if months else [],
        })


class LessonCompletionView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(summary='Отметить открытый урок без обязательных заданий пройденным', request=None,
                   responses={204: None, 404: MessageResponseSerializer, 409: MessageResponseSerializer})
    @transaction.atomic
    def post(self, request, lesson_id):
        user = get_object_or_404(User.objects.select_for_update(), pk=request.user.pk)
        month = visible_lessons(user).filter(pk=lesson_id).values_list('month', flat=True).first()
        branches = roadmap_branches(user, month) if month is not None else []
        node = next((node for branch in branches for node in branch['nodes']
                     if node['lessonId'] == lesson_id), None)
        if node is None:
            return Response({'message': 'Урок недоступен.'}, status=404)
        if node['status'] == SkillStatus.COMPLETED:
            return Response(status=204)
        if not node['canMarkComplete']:
            return Response({'message': 'Урок закроется после выполнения обязательных заданий или открытия темы.'}, status=409)
        LessonCompletion.objects.get_or_create(user=user, lesson_id=lesson_id)
        SkillStatusOverride.objects.filter(user=user, lesson_id=lesson_id, status=SkillStatus.ACTIVE).update(
            status=SkillStatus.COMPLETED,
        )
        return Response(status=204)
