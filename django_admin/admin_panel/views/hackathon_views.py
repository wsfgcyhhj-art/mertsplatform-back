from itertools import islice
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.achievement_icons import to_absolute_media_url
from admin_panel.api_utils import bounded_limit, safe_public_url, validate_safe_url
from admin_panel.models import Hackathon, HackathonStatus, RoleChoices
from admin_panel.services.github_service import GitHubValidationError, parse_github_repo_url
from admin_panel.services.hackathon_service import can_enter, find_hackathon, groupmates, register_team, submit_solution


class HackathonErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()


class ParticipantSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    avatarUrl = serializers.CharField(allow_null=True)
    activeAvatarFrame = serializers.CharField(allow_null=True)


class TeamSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    captainId = serializers.CharField()
    members = ParticipantSerializer(many=True)
    hasSubmission = serializers.BooleanField()


class PodiumSerializer(serializers.Serializer):
    place = serializers.IntegerField()
    team = TeamSerializer()
    prizeCoins = serializers.IntegerField()
    mentorScore = serializers.IntegerField()


class HackathonListItemSerializer(serializers.Serializer):
    id = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField()
    startsAt = serializers.DateTimeField()
    endsAt = serializers.DateTimeField()
    status = serializers.ChoiceField(choices=HackathonStatus.choices)
    isParticipating = serializers.BooleanField()
    teamStatus = serializers.ChoiceField(choices=('REGISTERED', 'SUBMITTED'), allow_null=True)


class HackathonListSerializer(serializers.Serializer):
    hackathons = HackathonListItemSerializer(many=True)


class TeamRegistrationSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    memberIds = serializers.ListField(child=serializers.CharField(max_length=64), max_length=3)

    def validate_memberIds(self, ids):
        if len(set(ids)) != len(ids) or self.context['request'].user.pk in ids:
            raise serializers.ValidationError('Выберите до трёх разных одногруппников. Капитан добавится автоматически.')
        return ids


class HackathonSubmitSerializer(serializers.Serializer):
    githubUrl = serializers.URLField(max_length=500, source='github_url')
    deployUrl = serializers.URLField(max_length=500, source='deploy_url')
    pitchNote = serializers.CharField(max_length=2500, allow_blank=True, required=False, default='', source='pitch_note')

    def validate_githubUrl(self, value):
        value = self.validate_deployUrl(value)
        try:
            parse_github_repo_url(value)
        except GitHubValidationError as exc:
            raise serializers.ValidationError('Укажите ссылку на репозиторий GitHub.') from exc
        return value

    def validate_deployUrl(self, value):
        try:
            value = validate_safe_url(value, allow_media_path=False)
            if urlsplit(value).username is not None:
                raise DjangoValidationError('Ссылка не должна содержать учётные данные.')
            return value
        except (DjangoValidationError, ValueError) as exc:
            raise serializers.ValidationError('Укажите корректную HTTP(S) ссылку без учётных данных.') from exc


class HackathonSubmissionSerializer(HackathonSubmitSerializer):
    submittedAt = serializers.DateTimeField(source='submitted_at', read_only=True)


class HackathonDetailSerializer(HackathonListItemSerializer):
    caseBrief = serializers.CharField()
    teams = TeamSerializer(many=True)
    podium = PodiumSerializer(many=True)
    eligibleMembers = ParticipantSerializer(many=True)
    myTeam = TeamSerializer(allow_null=True)
    mySubmission = HackathonSubmissionSerializer(allow_null=True)
    serverTime = serializers.DateTimeField()


def participant_data(user, request):
    return {'id': user.pk, 'name': (user.name or '').strip() or user.login,
            'avatarUrl': to_absolute_media_url(safe_public_url(user.avatar_url, media=True), request=request),
            'activeAvatarFrame': user.active_avatar_frame}


def team_data(team, request):
    return {'id': team.pk, 'name': team.name, 'captainId': team.captain_id,
            'members': [participant_data(user, request) for user in team.members.all()],
            'hasSubmission': hasattr(team, 'solution')}


def event_data(hackathon, now, team_status):
    return {'id': hackathon.pk, 'title': hackathon.title, 'description': hackathon.description,
            'startsAt': hackathon.starts_at, 'endsAt': hackathon.ends_at, 'status': hackathon.status_at(now),
            'isParticipating': bool(team_status), 'teamStatus': team_status}


class StudentHackathonView(APIView):
    permission_classes = (IsAuthenticated,)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.user.role != RoleChoices.STUDENT:
            raise PermissionDenied('Раздел хакатонов доступен студентам.')


class HackathonListView(APIView):
    @extend_schema(operation_id='hackathons_list', summary='Доступные хакатоны', responses=HackathonListSerializer)
    def get(self, request):
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        now = timezone.now()
        candidates = Hackathon.objects.only(
            'title', 'description', 'allowed_groups', 'starts_at', 'ends_at', 'status',
        )
        visible_events = (event for event in candidates.iterator(chunk_size=limit) if can_enter(event, request.user))
        visible_page = list(islice(visible_events, limit))
        membership = {
            hackathon_id: 'SUBMITTED' if submission_id else 'REGISTERED'
            for hackathon_id, submission_id in request.user.hackathon_teams.filter(
                hackathon_id__in=[event.pk for event in visible_page],
            ).values_list('hackathon_id', 'solution__pk')
        }
        events = [event_data(event, now, membership.get(event.pk)) for event in visible_page]
        return Response(HackathonListSerializer({'hackathons': events}).data)


class HackathonDetailView(APIView):
    @extend_schema(operation_id='hackathons_retrieve', summary='Кейс, команды и результаты хакатона', responses={200: HackathonDetailSerializer, 404: HackathonErrorSerializer})
    def get(self, request, hackathon_id):
        event = find_hackathon(hackathon_id, request.user)
        now = timezone.now()
        teams = list(event.teams.select_related('solution').prefetch_related('members'))
        data_by_team = {team.pk: team_data(team, request) for team in teams}
        my_team = next((team for team in teams if any(user.pk == request.user.pk for user in team.members.all())), None)
        my_submission = getattr(my_team, 'solution', None)
        prizes = (event.prize_1_coins, event.prize_2_coins, event.prize_3_coins)
        podium = []
        if event.status == HackathonStatus.FINISHED:
            podium = sorted([
                {'place': team.solution.place, 'team': data_by_team[team.pk], 'mentorScore': team.solution.mentor_score,
                 'prizeCoins': prizes[team.solution.place - 1]}
                for team in teams if hasattr(team, 'solution') and team.solution.place is not None
            ], key=lambda winner: winner['place'])
        candidates = []
        if request.user.role == RoleChoices.STUDENT and my_team is None and event.status_at(now) == HackathonStatus.ACTIVE:
            occupied = {member.pk for team in teams for member in team.members.all()}
            candidates = [participant_data(user, request) for user in groupmates(request.user).exclude(pk__in=occupied)]
        team_status = None
        if my_team is not None:
            team_status = 'SUBMITTED' if my_submission else 'REGISTERED'
        payload = {
            **event_data(event, now, team_status),
            'caseBrief': event.case_brief, 'teams': list(data_by_team.values()), 'podium': podium,
            'eligibleMembers': candidates, 'myTeam': data_by_team.get(my_team.pk) if my_team else None,
            'mySubmission': my_submission, 'serverTime': now,
        }
        return Response(HackathonDetailSerializer(payload).data)


class HackathonRegisterTeamView(StudentHackathonView):
    @extend_schema(summary='Зарегистрировать команду хакатона', request=TeamRegistrationSerializer,
                   responses={201: TeamSerializer, 404: HackathonErrorSerializer, 409: HackathonErrorSerializer})
    def post(self, request, hackathon_id):
        serializer = TeamRegistrationSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        team = register_team(hackathon_id, request.user, data['name'], data['memberIds'])
        return Response(TeamSerializer(team_data(team, request)).data, status=201)


class HackathonSubmitView(StudentHackathonView):
    @extend_schema(summary='Отправить или обновить решение хакатона', request=HackathonSubmitSerializer,
                   responses={200: HackathonSubmissionSerializer, 403: HackathonErrorSerializer,
                              404: HackathonErrorSerializer, 409: HackathonErrorSerializer})
    def post(self, request, hackathon_id):
        serializer = HackathonSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        solution = submit_solution(hackathon_id, request.user, **serializer.validated_data)
        return Response(HackathonSubmissionSerializer(solution).data)
