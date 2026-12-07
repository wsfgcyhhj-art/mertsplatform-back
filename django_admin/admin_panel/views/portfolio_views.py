from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.achievement_icons import normalize_icon_url, to_absolute_media_url
from admin_panel.api_utils import safe_public_url
from admin_panel.models import RoleChoices, User
from admin_panel.serializers import MessageResponseSerializer
from admin_panel.services.score_service import latest_accepted


class PortfolioAchievementSerializer(serializers.Serializer):
    id = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField()
    iconUrl = serializers.CharField()
    awardedAt = serializers.DateTimeField()


class PortfolioProjectSerializer(serializers.Serializer):
    taskTitle = serializers.CharField()
    topic = serializers.CharField()
    score = serializers.IntegerField(allow_null=True)
    maxScore = serializers.IntegerField(allow_null=True)
    solutionLink = serializers.URLField(allow_null=True)
    reviewedAt = serializers.DateTimeField(allow_null=True)


class PublicPortfolioSerializer(serializers.Serializer):
    login = serializers.CharField()
    name = serializers.CharField()
    groupNumber = serializers.CharField(allow_null=True)
    currentMonth = serializers.IntegerField()
    avatarUrl = serializers.CharField(allow_null=True)
    bannerUrl = serializers.CharField(allow_null=True)
    activeAvatarFrame = serializers.CharField(allow_null=True)
    streakCount = serializers.IntegerField()
    totalScore = serializers.IntegerField()
    achievements = PortfolioAchievementSerializer(many=True)
    acceptedProjects = PortfolioProjectSerializer(many=True)


class PublicPortfolioView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)

    @extend_schema(summary='Публичное портфолио студента', responses={200: PublicPortfolioSerializer, 404: MessageResponseSerializer})
    def get(self, request, login):
        headers = {'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex'}
        user = User.objects.filter(login=login, role=RoleChoices.STUDENT, is_active=True, is_public_portfolio=True).first()
        if user is None:
            return Response({'message': 'Портфолио недоступно.'}, status=404, headers=headers)
        awards = user.user_achievements.filter(achievement__is_active=True).select_related('achievement')
        accepted = latest_accepted(user.submissions.all()).select_related('task').order_by('-reviewed_at', '-created_at', 'id')
        payload = {
            'login': user.login,
            'name': (user.name or '').strip() or user.login,
            'groupNumber': user.group_number,
            'currentMonth': user.current_month,
            'avatarUrl': to_absolute_media_url(safe_public_url(user.avatar_url, media=True), request=request),
            'bannerUrl': to_absolute_media_url(safe_public_url(user.banner_url, media=True), request=request),
            'activeAvatarFrame': user.active_avatar_frame,
            'streakCount': user.streak_count,
            'totalScore': user.calculate_total_score(),
            'achievements': [
                {'id': award.achievement_id, 'title': award.achievement.title,
                 'description': award.achievement.description, 'awardedAt': award.awarded_at,
                 'iconUrl': normalize_icon_url(award.achievement.icon_url, request=request, absolute=True)}
                for award in awards
            ],
            'acceptedProjects': [
                {'taskTitle': work.task.title, 'topic': work.task.topic, 'score': work.score,
                 'maxScore': work.task.max_score, 'solutionLink': safe_public_url(work.solution_link),
                 'reviewedAt': work.reviewed_at}
                for work in accepted
            ],
        }
        return Response(PublicPortfolioSerializer(payload).data, headers=headers)
