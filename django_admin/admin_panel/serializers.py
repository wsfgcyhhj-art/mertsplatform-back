import html
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator


def validate_new_password(value, user=None):
    try:
        validate_password(value, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(exc.messages)
    return value

from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from admin_panel.achievement_icons import normalize_icon_url, to_absolute_media_url
from admin_panel.models import (
    User,
    Lesson,
    Task,
    TaskDeadlineExtension,
    Submission,
    ScoreAdjustment,
    Achievement,
    UserAchievement,
    StudyGroup,
    RoleChoices,
    SubmissionStatusChoices,
)


class ShortUserSerializer(serializers.ModelSerializer):
    avatarFrame = serializers.CharField(source='active_avatar_frame', read_only=True, allow_null=True)

    class Meta:
        model = User
        fields = ('id', 'login', 'name', 'role', 'avatar_url', 'avatarFrame', 'group_number')

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['name'] = (data.get('name') or '').strip() or data.get('login')
        data['avatar_url'] = to_absolute_media_url(data.get('avatar_url'), request=self.context.get('request'))
        return data


class ShortTaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = ('id', 'title', 'month', 'order', 'has_score', 'max_score', 'is_bonus')


class UserProfileSerializer(serializers.ModelSerializer):
    has_subscription = serializers.BooleanField(read_only=True)
    subscription_expires_at = serializers.DateTimeField(read_only=True)
    must_change_password = serializers.BooleanField(read_only=True)
    isTelegramConnected = serializers.SerializerMethodField()
    telegramUsername = serializers.CharField(source='telegram_username', read_only=True)
    avatarUrl = serializers.CharField(source='avatar_url', read_only=True)
    bannerUrl = serializers.CharField(source='banner_url', read_only=True)
    groupNumber = serializers.CharField(source='group_number', read_only=True)
    groupId = serializers.SerializerMethodField()
    isPublicPortfolio = serializers.BooleanField(source='is_public_portfolio', read_only=True)
    currentMonth = serializers.IntegerField(source='current_month', read_only=True)
    streakCount = serializers.IntegerField(source='streak_count', read_only=True)
    streakFreezes = serializers.IntegerField(source='streak_freezes', read_only=True)
    deadlineBoosters = serializers.IntegerField(source='deadline_boosters', read_only=True)
    avatarFrame = serializers.CharField(source='active_avatar_frame', read_only=True, allow_null=True)
    activeAvatarFrame = serializers.CharField(source='active_avatar_frame', read_only=True, allow_null=True)
    unlockedAvatarFrames = serializers.JSONField(source='unlocked_avatar_frames', read_only=True)
    totalScore = serializers.SerializerMethodField()
    tasksAcceptedCount = serializers.SerializerMethodField()
    baseRole = serializers.SerializerMethodField()
    activeRole = serializers.SerializerMethodField()
    availableRoles = serializers.SerializerMethodField()
    referralCode = serializers.CharField(source='referral_code', read_only=True, allow_null=True)
    seniorMentorId = serializers.CharField(source='senior_mentor_id', read_only=True, allow_null=True)

    class Meta:
        model = User
        fields = (
            'id',
            'login',
            'role',
            'baseRole',
            'activeRole',
            'availableRoles',
            'referralCode',
            'seniorMentorId',
            'name',
            'telegram',
            'has_subscription', 'subscription_expires_at', 'must_change_password',
            'isTelegramConnected',
            'telegramUsername',
            'groupNumber',
            'groupId',
            'isPublicPortfolio',
            'currentMonth',
            'avatarUrl',
            'bannerUrl',
            'avatarFrame',
            'activeAvatarFrame',
            'unlockedAvatarFrames',
            'streakCount',
            'streakFreezes',
            'deadlineBoosters',
            'totalScore',
            'tasksAcceptedCount',
            'created_at',
        )

    @extend_schema_field(serializers.BooleanField)
    def get_isTelegramConnected(self, obj) -> bool:
        return bool(obj.telegram_chat_id)

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_groupId(self, obj):
        if not obj.study_group_id:
            return None
        try:
            return obj.study_group.id
        except StudyGroup.DoesNotExist:
            return None

    @extend_schema_field(serializers.IntegerField)
    def get_totalScore(self, obj) -> int:
        annotated = getattr(obj, 'total_score', None)
        if annotated is not None:
            return int(annotated)
        return obj.calculate_total_score()

    @extend_schema_field(serializers.IntegerField)
    def get_tasksAcceptedCount(self, obj) -> int:
        annotated = getattr(obj, 'tasks_accepted_count', None)
        if annotated is not None:
            return int(annotated)
        return obj.accepted_tasks_count()

    @extend_schema_field(serializers.CharField)
    def get_baseRole(self, obj) -> str:
        from admin_panel.services.rbac_service import canonical_role
        return canonical_role(obj.role)

    @extend_schema_field(serializers.CharField)
    def get_activeRole(self, obj) -> str:
        from admin_panel.services.rbac_service import get_active_role
        return get_active_role(obj)

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_availableRoles(self, obj) -> list[str]:
        from admin_panel.services.rbac_service import get_available_roles
        return get_available_roles(obj)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        data['name'] = (data.get('name') or '').strip() or data.get('login')
        data['avatarUrl'] = to_absolute_media_url(data.get('avatarUrl'), request=request)
        data['bannerUrl'] = to_absolute_media_url(data.get('bannerUrl'), request=request)
        return data


class RegisterSerializer(serializers.Serializer):
    login = serializers.CharField(min_length=3, max_length=255)
    password = serializers.CharField(min_length=8, max_length=1024, trim_whitespace=False, validators=[validate_new_password])
    groupNumber = serializers.CharField(max_length=64, required=False, allow_blank=True)
    name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    telegram = serializers.CharField(required=False, allow_blank=True, max_length=255)
    groupId = serializers.CharField(required=False, allow_blank=True, max_length=64)
    currentMonth = serializers.IntegerField(required=False)

    def validate(self, attrs):
        candidate = User(
            login=(attrs.get('login') or '').strip(),
            name=(attrs.get('name') or '').strip() or None,
        )
        try:
            validate_new_password(attrs['password'], user=candidate)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({'password': exc.detail})
        return attrs


class LoginSerializer(serializers.Serializer):
    login = serializers.CharField()
    password = serializers.CharField(max_length=1024, trim_whitespace=False)


class ChangePasswordSerializer(serializers.Serializer):
    currentPassword = serializers.CharField(max_length=1024, trim_whitespace=False)
    newPassword = serializers.CharField(min_length=8, max_length=1024, trim_whitespace=False, validators=[validate_new_password])


class LessonSerializer(serializers.ModelSerializer):
    videoLink = serializers.URLField(source='video_link', max_length=500, validators=[URLValidator(schemes=['http', 'https'])])
    youtubeId = serializers.CharField(source='youtube_id', max_length=128)
    groupNumber = serializers.CharField(source='group_number', max_length=64)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    updatedAt = serializers.DateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = Lesson
        fields = (
            'id',
            'title',
            'videoLink',
            'youtubeId',
            'groupNumber',
            'month',
            'order',
            'createdAt',
            'updatedAt',
        )


class ShortMySubmissionSerializer(serializers.Serializer):
    id = serializers.CharField()
    status = serializers.ChoiceField(choices=SubmissionStatusChoices.choices)
    score = serializers.IntegerField(allow_null=True)
    solutionLink = serializers.CharField()
    reviewerComment = serializers.CharField(allow_null=True)
    version = serializers.IntegerField()
    createdAt = serializers.DateTimeField()


class TaskSerializer(serializers.ModelSerializer):
    groupNumber = serializers.CharField(source="group_number", required=False, allow_blank=True, allow_null=True, max_length=64)
    exampleLink = serializers.URLField(source='example_link', allow_null=True, allow_blank=True, required=False, max_length=500, validators=[URLValidator(schemes=['http', 'https'])])
    attachmentLink = serializers.URLField(source='attachment_link', allow_null=True, allow_blank=True, required=False, max_length=500, validators=[URLValidator(schemes=['http', 'https'])])
    hasScore = serializers.BooleanField(source='has_score', default=False)
    maxScore = serializers.IntegerField(source='max_score', allow_null=True, required=False)
    isBonus = serializers.BooleanField(source='is_bonus', default=False)
    deadline = serializers.DateTimeField(allow_null=True, required=False)
    personalDeadline = serializers.SerializerMethodField()
    mySubmission = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    updatedAt = serializers.DateTimeField(source='updated_at', read_only=True)

    def validate_exampleLink(self, value):
        return value or None

    def validate_attachmentLink(self, value):
        return value or None

    def validate_groupNumber(self, value):
        from admin_panel.models import StudyGroup
        if value in (None, '', 'ALL'):
            return value
        value = value.strip().lower()
        if not StudyGroup.objects.filter(name=value, is_active=True).exists():
            raise serializers.ValidationError('Выберите активную учебную группу.')
        return value

    class Meta:
        model = Task
        fields = (
            'id',
            'title',
            'description',
            'topic', 'groupNumber',
            'month',
            'order',
            'exampleLink',
            'attachmentLink',
            'hasScore',
            'maxScore',
            'isBonus',
            'deadline',
            'personalDeadline',
            'mySubmission',
            'createdAt',
            'updatedAt',
        )

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_personalDeadline(self, obj):
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return obj.deadline
        if 'deadline_extensions_map' in self.context:
            ext_until = self.context['deadline_extensions_map'].get(obj.id)
        else:
            ext_until = (
                TaskDeadlineExtension.objects.filter(task_id=obj.id, user_id=request.user.id)
                .values_list('extended_until', flat=True)
                .first()
            )
        return ext_until or obj.deadline

    @extend_schema_field(ShortMySubmissionSerializer(allow_null=True))
    def get_mySubmission(self, obj):
        request = self.context.get('request')
        if not request or not request.user or not request.user.is_authenticated:
            return None
        if 'my_submissions_map' in self.context:
            last_sub = self.context['my_submissions_map'].get(obj.id)
        else:
            last_sub = (
                Submission.objects.filter(task_id=obj.id, user_id=request.user.id)
                .order_by('-version', '-created_at')
                .first()
            )
        if not last_sub:
            return None
        return {
            'id': last_sub.id,
            'status': last_sub.status,
            'score': last_sub.score,
            'solutionLink': last_sub.solution_link,
            'reviewerComment': last_sub.reviewer_comment,
            'version': last_sub.version,
            'createdAt': last_sub.created_at,
        }


class AiCheckInfoSerializer(serializers.Serializer):
    hasFeedback = serializers.BooleanField()
    feedback = serializers.CharField(allow_null=True)
    feedbackEscaped = serializers.CharField(allow_null=True)
    reviewedAt = serializers.DateTimeField(allow_null=True)


class SubmissionSerializer(serializers.ModelSerializer):
    userId = serializers.CharField(source='user_id')
    taskId = serializers.CharField(source='task_id')
    reviewerId = serializers.CharField(source='reviewer_id', allow_null=True, read_only=True)
    solutionLink = serializers.CharField(source='solution_link')
    reviewerComment = serializers.CharField(source='reviewer_comment', allow_null=True, required=False)
    voiceFeedbackUrl = serializers.CharField(source='voice_feedback_url', allow_null=True, required=False)
    aiFeedback = serializers.CharField(source='ai_feedback', allow_null=True, read_only=True)
    aiReviewedAt = serializers.DateTimeField(source='ai_reviewed_at', allow_null=True, read_only=True)
    aiCheck = serializers.SerializerMethodField()
    reviewedAt = serializers.DateTimeField(source='reviewed_at', allow_null=True, read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    updatedAt = serializers.DateTimeField(source='updated_at', read_only=True)
    user = ShortUserSerializer(read_only=True)
    task = ShortTaskSerializer(read_only=True)

    class Meta:
        model = Submission
        fields = (
            'id',
            'userId',
            'taskId',
            'reviewerId',
            'version',
            'comment',
            'solutionLink',
            'status',
            'score',
            'reviewerComment',
            'voiceFeedbackUrl',
            'aiFeedback',
            'aiReviewedAt',
            'aiCheck',
            'reviewedAt',
            'createdAt',
            'updatedAt',
            'user',
            'task',
        )

    @extend_schema_field(AiCheckInfoSerializer)
    def get_aiCheck(self, obj):
        raw = obj.ai_feedback
        return {
            'hasFeedback': bool(raw),
            'feedback': raw,
            'feedbackEscaped': html.escape(raw) if raw is not None else None,
            'reviewedAt': obj.ai_reviewed_at,
        }


class ScoreAdjustmentSerializer(serializers.ModelSerializer):
    userId = serializers.CharField(source='user_id')
    adminId = serializers.CharField(source='admin_id', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = ScoreAdjustment
        fields = ('id', 'userId', 'adminId', 'amount', 'reason', 'month', 'createdAt')


class AchievementSerializer(serializers.ModelSerializer):
    iconUrl = serializers.CharField(source='icon_url')
    triggerType = serializers.CharField(source='trigger_type')
    isActive = serializers.BooleanField(source='is_active')
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = Achievement
        fields = (
            'id',
            'code',
            'title',
            'description',
            'iconUrl',
            'category',
            'triggerType',
            'threshold',
            'points',
            'criteria',
            'isActive',
            'createdAt',
        )

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['iconUrl'] = normalize_icon_url(
            instance.icon_url,
            request=self.context.get('request'),
            absolute=True,
        )
        return data


class UserAchievementSerializer(serializers.ModelSerializer):
    userId = serializers.CharField(source='user_id')
    achievementId = serializers.CharField(source='achievement_id')
    achievement = AchievementSerializer(read_only=True)
    awardedAt = serializers.DateTimeField(source='awarded_at')

    class Meta:
        model = UserAchievement
        fields = ('id', 'userId', 'achievementId', 'achievement', 'awardedAt')


class EmptyRequestSerializer(serializers.Serializer):
    """No structured request body for endpoints documented with explicit responses."""
    pass


class SubmissionReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=SubmissionStatusChoices.choices, required=False)
    score = serializers.IntegerField(min_value=0, required=False)
    reviewerComment = serializers.CharField(max_length=10000, required=False, allow_null=True, allow_blank=True)
    voiceFeedbackUrl = serializers.CharField(max_length=500, required=False, allow_null=True, allow_blank=True,
                                            validators=[URLValidator(schemes=['http', 'https'])])
    expectedUpdatedAt = serializers.DateTimeField(required=False, allow_null=True)


class ScoreAdjustmentRequestSerializer(serializers.Serializer):
    userId = serializers.CharField(max_length=64)
    amount = serializers.IntegerField(min_value=-10000, max_value=10000)
    reason = serializers.CharField(max_length=5000)
    month = serializers.IntegerField(min_value=1, max_value=24, default=1)


class ErrorResponseSerializer(serializers.Serializer):
    statusCode = serializers.IntegerField(required=False)
    error = serializers.CharField(required=False)
    code = serializers.CharField(required=False)
    message = serializers.JSONField(required=False)
    detail = serializers.CharField(required=False)


class CodeMessageErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()


class MessageResponseSerializer(serializers.Serializer):
    message = serializers.CharField()


class SuccessMessageResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    message = serializers.CharField(required=False)


class PaginatedMetaMixin(serializers.Serializer):
    total = serializers.IntegerField(required=False)
    page = serializers.IntegerField(required=False)
    limit = serializers.IntegerField(required=False)
    totalPages = serializers.IntegerField(required=False)


class MediaAssetMetaSerializer(serializers.Serializer):
    id = serializers.CharField()
    url = serializers.CharField()
    mimeType = serializers.CharField()
    sizeBytes = serializers.IntegerField()


class PresetMediaItemSerializer(serializers.Serializer):
    slug = serializers.CharField()
    title = serializers.CharField()
    url = serializers.CharField()
    dataUri = serializers.CharField()


class PresetAchievementIconSerializer(serializers.Serializer):
    slug = serializers.CharField()
    legacyKey = serializers.CharField(allow_blank=True)
    code = serializers.CharField(allow_blank=True)
    label = serializers.CharField(allow_blank=True)
    color = serializers.CharField(allow_blank=True)
    url = serializers.CharField()
    dataUri = serializers.CharField()


class MediaPresetsCatalogResponseSerializer(serializers.Serializer):
    banners = PresetMediaItemSerializer(many=True)
    avatars = PresetMediaItemSerializer(many=True)
    achievementIcons = PresetAchievementIconSerializer(many=True)
