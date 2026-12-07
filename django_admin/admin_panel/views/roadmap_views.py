from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.models import LessonCompletion, SubmissionStatusChoices
from admin_panel.serializers import MessageResponseSerializer
from admin_panel.services.learning_service import roadmap_branches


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
    status = serializers.ChoiceField(choices=('COMPLETED', 'ACTIVE', 'LOCKED'))
    progress = serializers.IntegerField(min_value=0, max_value=100)
    canMarkComplete = serializers.BooleanField()
    tasks = RoadmapTaskSerializer(many=True)


class RoadmapBranchSerializer(serializers.Serializer):
    name = serializers.CharField()
    nodes = RoadmapNodeSerializer(many=True)


class RoadmapSerializer(serializers.Serializer):
    month = serializers.IntegerField()
    branches = RoadmapBranchSerializer(many=True)


class RoadmapView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(summary='Карта навыков на текущий месяц', responses=RoadmapSerializer)
    def get(self, request):
        return Response({'month': max(1, request.user.current_month or 1), 'branches': roadmap_branches(request.user)})


class LessonCompletionView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(summary='Отметить открытый урок без обязательных заданий пройденным', request=None,
                   responses={204: None, 404: MessageResponseSerializer, 409: MessageResponseSerializer})
    def post(self, request, lesson_id):
        node = next((node for branch in roadmap_branches(request.user) for node in branch['nodes']
                     if node['lessonId'] == lesson_id), None)
        if node is None:
            return Response({'message': 'Урок недоступен.'}, status=404)
        if node['status'] == 'COMPLETED':
            return Response(status=204)
        if not node['canMarkComplete']:
            return Response({'message': 'Урок закроется после выполнения обязательных заданий или открытия темы.'}, status=409)
        LessonCompletion.objects.get_or_create(user=request.user, lesson_id=lesson_id)
        return Response(status=204)
