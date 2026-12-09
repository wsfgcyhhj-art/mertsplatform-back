from datetime import datetime, time, timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.api_utils import bounded_limit, validate_safe_url
from admin_panel.models import (
    AssistantConversation,
    AssistantMessage,
    ChatMessage,
    ChatParticipant,
    ChatRoom,
    FeedbackCategory,
    FeedbackStatus,
    Lesson,
    LessonQuiz,
    Notification,
    QuizAttempt,
    QuizQuestion,
    ReferralReward,
    ReferralStatus,
    RoleChoices,
    ScoreAdjustment,
    StudentDocument,
    StudentFeedback,
    User,
)
from admin_panel.serializers import ErrorResponseSerializer, MessageResponseSerializer
from admin_panel.services.assistant_service import ask_student_assistant
from admin_panel.services.group_service import normalize_group_number
from admin_panel.services.learning_service import visible_lessons
from admin_panel.services.rbac_service import (
    is_owner_or_curator,
    can_edit_curriculum,
    get_active_role,
    is_active_staff,
    is_staff_user,
    managed_group_names,
)
from admin_panel.throttles import AssistantThrottle

BISHKEK_TZ = ZoneInfo('Asia/Bishkek')


# --- Assistant ---
class AssistantConversationSerializer(serializers.ModelSerializer):
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)
    updatedAt = serializers.DateTimeField(source='updated_at', read_only=True)

    class Meta:
        model = AssistantConversation
        fields = ('id', 'title', 'createdAt', 'updatedAt')
        read_only_fields = ('id', 'createdAt', 'updatedAt')


class AssistantMessageSerializer(serializers.ModelSerializer):
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = AssistantMessage
        fields = ('id', 'role', 'content', 'sources', 'createdAt')


class AssistantAskRequestSerializer(serializers.Serializer):
    message = serializers.CharField(min_length=1, max_length=1500)


class AssistantAskResponseSerializer(serializers.Serializer):
    userMessage = AssistantMessageSerializer()
    assistantMessage = AssistantMessageSerializer()


class AssistantChatsView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = AssistantConversationSerializer

    def get_throttles(self):
        return [AssistantThrottle()] if self.request.method == 'POST' else []

    @extend_schema(operation_id='assistant_chats_list', summary='Список диалогов AI-ассистента', responses={200: AssistantConversationSerializer(many=True)})
    def get(self, request):
        limit, err = bounded_limit(request, default=50)
        if err:
            return Response({'message': err}, status=400)
        qs = AssistantConversation.objects.filter(user=request.user)[:limit]
        return Response(AssistantConversationSerializer(qs, many=True).data)

    @extend_schema(operation_id='assistant_chats_create', summary='Создать новый диалог AI-ассистента', request=AssistantConversationSerializer, responses={201: AssistantConversationSerializer, 429: ErrorResponseSerializer})
    def post(self, request):
        title = (request.data.get('title') if isinstance(request.data, dict) else '') or 'Новый диалог'
        conv = AssistantConversation.objects.create(user=request.user, title=str(title)[:255])
        return Response(AssistantConversationSerializer(conv).data, status=status.HTTP_201_CREATED)


class AssistantMessagesView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = AssistantAskRequestSerializer

    def get_throttles(self):
        return [AssistantThrottle()] if self.request.method == 'POST' else []

    @extend_schema(operation_id='assistant_messages_list', summary='Сообщения диалога AI-ассистента', responses={200: AssistantMessageSerializer(many=True), 404: ErrorResponseSerializer})
    def get(self, request, id: str):
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        conv = AssistantConversation.objects.filter(pk=id, user=request.user).first()
        if not conv:
            return Response({'message': 'Not found'}, status=404)
        return Response(AssistantMessageSerializer(conv.messages.all()[:limit], many=True).data)

    @extend_schema(operation_id='assistant_messages_create', summary='Задать вопрос AI-ассистенту по расписанию/ДЗ/табелю', request=AssistantAskRequestSerializer, responses={201: AssistantAskResponseSerializer, 400: ErrorResponseSerializer, 404: ErrorResponseSerializer, 429: ErrorResponseSerializer})
    def post(self, request, id: str):
        ser = AssistantAskRequestSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        q_text = ser.validated_data['message'].strip()
        if not q_text:
            return Response({'message': 'Сообщение не может быть пустым'}, status=400)

        daily_limit = int(getattr(settings, 'AI_ASSISTANT_DAILY_LIMIT', 30))
        today_local = timezone.localdate(timezone=BISHKEK_TZ)
        day_start = datetime.combine(today_local, time.min, tzinfo=BISHKEK_TZ).astimezone(dt_timezone.utc)

        with transaction.atomic():
            User.objects.select_for_update().only('pk').get(pk=request.user.pk)
            conv = AssistantConversation.objects.filter(pk=id, user=request.user).first()
            if not conv:
                return Response({'message': 'Not found'}, status=404)
            used_today = AssistantMessage.objects.filter(
                conversation__user=request.user,
                role='user',
                created_at__gte=day_start,
            ).count()
            if used_today >= daily_limit:
                return Response(
                    {'message': f'Дневной лимит сообщений к AI-ассистенту исчерпан ({daily_limit} в сутки). Попробуйте завтра.'},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )
            user_msg = AssistantMessage.objects.create(conversation=conv, role='user', content=q_text, sources=[])

        reply, sources = ask_student_assistant(request.user, q_text)
        bot_msg = AssistantMessage.objects.create(conversation=conv, role='assistant', content=reply, sources=sources)
        AssistantConversation.objects.filter(pk=conv.pk).update(updated_at=timezone.now())
        return Response({
            'userMessage': AssistantMessageSerializer(user_msg).data,
            'assistantMessage': AssistantMessageSerializer(bot_msg).data,
        }, status=status.HTTP_201_CREATED)


# --- Notifications ---
class NotificationSerializer(serializers.ModelSerializer):
    isRead = serializers.BooleanField(source='is_read')
    createdAt = serializers.DateTimeField(source='created_at')

    class Meta:
        model = Notification
        fields = ('id', 'kind', 'title', 'body', 'payload', 'isRead', 'createdAt')


class NotificationListResponseSerializer(serializers.Serializer):
    unreadCount = serializers.IntegerField()
    notifications = NotificationSerializer(many=True)


class NotificationsListView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = NotificationListResponseSerializer

    @extend_schema(operation_id='notifications_list', summary='In-App уведомления и счётчик непрочитанных', responses={200: NotificationListResponseSerializer})
    def get(self, request):
        limit, err = bounded_limit(request, default=50)
        if err:
            return Response({'message': err}, status=400)
        qs = Notification.objects.filter(user=request.user)
        return Response({
            'unreadCount': qs.filter(is_read=False).count(),
            'notifications': NotificationSerializer(qs[:limit], many=True).data,
        })


class NotificationReadView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = MessageResponseSerializer

    @extend_schema(operation_id='notification_mark_read', summary='Отметить уведомление прочитанным', request=None, responses={200: MessageResponseSerializer, 404: ErrorResponseSerializer})
    def post(self, request, id: str):
        n = Notification.objects.filter(pk=id, user=request.user).first()
        if not n:
            return Response({'message': 'Not found'}, status=404)
        n.is_read = True
        n.save(update_fields=['is_read'])
        return Response({'message': 'Read'})


class NotificationsReadAllView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = MessageResponseSerializer

    @extend_schema(operation_id='notifications_mark_all_read', summary='Отметить все уведомления прочитанными', request=None, responses={200: MessageResponseSerializer})
    def post(self, request):
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response({'message': 'All read'})


# --- Chats ---
class ChatRoomSerializer(serializers.ModelSerializer):
    isGroup = serializers.BooleanField(source='is_group')
    groupId = serializers.CharField(source='group_id', allow_null=True, required=False)

    class Meta:
        model = ChatRoom
        fields = ('id', 'name', 'isGroup', 'groupId', 'created_at', 'updated_at')
        read_only_fields = ('id', 'created_at', 'updated_at')


class ChatCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    isGroup = serializers.BooleanField(default=False)
    peerUserId = serializers.CharField(required=False)


class ChatMessageSerializer(serializers.ModelSerializer):
    senderId = serializers.CharField(source='sender_id', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = ChatMessage
        fields = ('id', 'senderId', 'content', 'createdAt')


class ChatSendMessageSerializer(serializers.Serializer):
    content = serializers.CharField(min_length=1, max_length=2000)


class ChatsListView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = ChatRoomSerializer

    @extend_schema(operation_id='chats_list', summary='Список чатов пользователя (групповой и личные)', responses={200: ChatRoomSerializer(many=True)})
    def get(self, request):
        limit, err = bounded_limit(request, default=50)
        if err:
            return Response({'message': err}, status=400)
        rooms = ChatRoom.objects.filter(participants__user=request.user).distinct()[:limit]
        return Response(ChatRoomSerializer(rooms, many=True).data)

    @extend_schema(operation_id='chats_create', summary='Создать чат (личный с ментором или групповой)', request=ChatCreateSerializer, responses={201: ChatRoomSerializer, 400: ErrorResponseSerializer, 403: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request):
        ser = ChatCreateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        peer = None
        if d.get('peerUserId'):
            peer = User.objects.filter(pk=d['peerUserId']).first()
            if peer and not is_active_staff(request.user):
                same_group = bool(request.user.study_group_id and peer.study_group_id == request.user.study_group_id)
                if not is_staff_user(peer) and not same_group:
                    return Response({'message': 'Forbidden'}, status=403)
        room = ChatRoom.objects.create(
            name=d.get('name') or 'Личный чат',
            is_group=d['isGroup'],
            group_id=request.user.study_group_id if d['isGroup'] else None,
        )
        ChatParticipant.objects.get_or_create(room=room, user=request.user)
        if peer:
            ChatParticipant.objects.get_or_create(room=room, user=peer)
        return Response(ChatRoomSerializer(room).data, status=status.HTTP_201_CREATED)


class ChatMessagesView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = ChatSendMessageSerializer

    @extend_schema(operation_id='chat_messages_list', summary='Сообщения чата', responses={200: ChatMessageSerializer(many=True), 403: ErrorResponseSerializer})
    def get(self, request, id: str):
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        if not ChatParticipant.objects.filter(room_id=id, user=request.user).exists():
            return Response({'message': 'Forbidden'}, status=403)
        msgs = ChatMessage.objects.filter(room_id=id).select_related('sender').order_by('created_at')[:limit]
        return Response(ChatMessageSerializer(msgs, many=True).data)

    @extend_schema(operation_id='chat_messages_send', summary='Отправить сообщение в чат', request=ChatSendMessageSerializer, responses={201: ChatMessageSerializer, 403: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request, id: str):
        if not ChatParticipant.objects.filter(room_id=id, user=request.user).exists():
            return Response({'message': 'Forbidden'}, status=403)
        ser = ChatSendMessageSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        msg = ChatMessage.objects.create(room_id=id, sender=request.user, content=ser.validated_data['content'])
        ChatRoom.objects.filter(pk=id).update(updated_at=timezone.now())
        return Response(ChatMessageSerializer(msg).data, status=status.HTTP_201_CREATED)


# --- Quizzes ---
class QuizQuestionPublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuizQuestion
        fields = ('id', 'order', 'question', 'options')


class QuizQuestionCreateSerializer(serializers.Serializer):
    order = serializers.IntegerField(default=1)
    question = serializers.CharField()
    options = serializers.ListField(child=serializers.CharField(), min_length=2)
    correctIndex = serializers.IntegerField(min_value=0)


class LessonQuizCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    passingScore = serializers.IntegerField(default=70, min_value=1, max_value=100)
    questions = QuizQuestionCreateSerializer(many=True, min_length=1)


class LessonQuizPublicSerializer(serializers.ModelSerializer):
    passingScore = serializers.IntegerField(source='passing_score')
    questions = QuizQuestionPublicSerializer(many=True, read_only=True)

    class Meta:
        model = LessonQuiz
        fields = ('id', 'lesson_id', 'title', 'passingScore', 'questions')


class QuizSubmitSerializer(serializers.Serializer):
    answers = serializers.ListField(child=serializers.IntegerField(min_value=0))


class QuizAttemptSerializer(serializers.ModelSerializer):
    maxScore = serializers.IntegerField(source='max_score')
    createdAt = serializers.DateTimeField(source='created_at')

    class Meta:
        model = QuizAttempt
        fields = ('id', 'score', 'maxScore', 'passed', 'createdAt')


class LessonQuizView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = LessonQuizPublicSerializer

    @extend_schema(operation_id='lesson_quiz_get', summary='Получить онлайн-квиз урока (без правильных ответов)', responses={200: LessonQuizPublicSerializer, 404: ErrorResponseSerializer})
    def get(self, request, lesson_id: str):
        if not is_active_staff(request.user) and not visible_lessons(request.user).filter(pk=lesson_id).exists():
            return Response({'message': 'Quiz not found'}, status=404)
        quiz = LessonQuiz.objects.prefetch_related('questions').filter(lesson_id=lesson_id, is_active=True).first()
        if not quiz:
            return Response({'message': 'Quiz not found'}, status=404)
        return Response(LessonQuizPublicSerializer(quiz).data)

    @extend_schema(operation_id='lesson_quiz_create', summary='Создать или обновить квиз урока (staff)', request=LessonQuizCreateSerializer, responses={201: LessonQuizPublicSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request, lesson_id: str):
        if not can_edit_curriculum(request.user):
            return Response({'message': 'Forbidden'}, status=403)
        lesson = Lesson.objects.filter(pk=lesson_id).first()
        if not lesson:
            return Response({'message': 'Lesson not found'}, status=404)
        if get_active_role(request.user) == RoleChoices.SENIOR_MENTOR:
            allowed_grps = {normalize_group_number(g) for g in (managed_group_names(request.user) or []) if g}
            lesson_grp = normalize_group_number(lesson.group_number)
            if not lesson_grp or lesson_grp == 'all' or lesson_grp not in allowed_grps:
                return Response({'message': 'Forbidden'}, status=403)
        ser = LessonQuizCreateSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        quiz, _ = LessonQuiz.objects.update_or_create(
            lesson=lesson,
            defaults={'title': d['title'], 'passing_score': d['passingScore'], 'is_active': True},
        )
        quiz.questions.all().delete()
        for q in d['questions']:
            QuizQuestion.objects.create(
                quiz=quiz, order=q['order'], question=q['question'], options=q['options'], correct_index=q['correctIndex'],
            )
        return Response(LessonQuizPublicSerializer(quiz).data, status=status.HTTP_201_CREATED)


class LessonQuizSubmitView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = QuizSubmitSerializer

    @extend_schema(operation_id='lesson_quiz_submit', summary='Отправить ответы квиза и получить результат', request=QuizSubmitSerializer, responses={201: QuizAttemptSerializer, 404: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request, lesson_id: str):
        if not is_active_staff(request.user) and not visible_lessons(request.user).filter(pk=lesson_id).exists():
            return Response({'message': 'Quiz not found'}, status=404)
        quiz = LessonQuiz.objects.prefetch_related('questions').filter(lesson_id=lesson_id, is_active=True).first()
        if not quiz:
            return Response({'message': 'Quiz not found'}, status=404)
        ser = QuizSubmitSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        answers = ser.validated_data['answers']
        questions = list(quiz.questions.order_by('order'))
        correct = sum(1 for i, q in enumerate(questions) if i < len(answers) and answers[i] == q.correct_index)
        total = len(questions)
        pct = round((correct * 100) / total) if total else 0
        attempt = QuizAttempt.objects.create(
            quiz=quiz, user=request.user, answers=answers, score=pct, max_score=100, passed=(pct >= quiz.passing_score),
        )
        return Response(QuizAttemptSerializer(attempt).data, status=status.HTTP_201_CREATED)


# --- Documents, Referrals, Feedback ---
class StudentDocumentSerializer(serializers.ModelSerializer):
    userId = serializers.CharField(source='user_id', required=False)
    docType = serializers.CharField(source='doc_type')
    fileUrl = serializers.CharField(source='file_url')
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = StudentDocument
        fields = ('id', 'userId', 'docType', 'title', 'fileUrl', 'createdAt')
        read_only_fields = ('id', 'createdAt')

    def validate_fileUrl(self, value):
        try:
            cleaned = validate_safe_url(value, allow_media_path=True, max_length=500)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message)
        if not cleaned:
            raise serializers.ValidationError('Укажите корректную ссылку на документ.')
        return cleaned


class ProfileDocumentsView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = StudentDocumentSerializer

    @extend_schema(operation_id='profile_documents_list', summary='Документы и сертификаты студента', responses={200: StudentDocumentSerializer(many=True)})
    def get(self, request):
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        docs = StudentDocument.objects.filter(user=request.user).select_related('issued_by', 'media_asset')[:limit]
        return Response(StudentDocumentSerializer(docs, many=True).data)

    @extend_schema(operation_id='profile_documents_create', summary='Выдать документ/сертификат студенту (OWNER/CURATOR)', request=StudentDocumentSerializer, responses={201: StudentDocumentSerializer, 403: ErrorResponseSerializer})
    def post(self, request):
        if not is_owner_or_curator(request.user):
            return Response({'message': 'Curator or Owner required'}, status=403)
        ser = StudentDocumentSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        target = User.objects.filter(pk=d.get('user_id')).first()
        if not target:
            return Response({'message': 'User not found'}, status=404)
        doc = StudentDocument.objects.create(
            user=target, doc_type=d['doc_type'], title=d['title'], file_url=d['file_url'], issued_by=request.user,
        )
        return Response(StudentDocumentSerializer(doc).data, status=status.HTTP_201_CREATED)


class ReferralRewardSerializer(serializers.ModelSerializer):
    rewardCoins = serializers.IntegerField(source='reward_coins')
    referredUserId = serializers.CharField(source='referred_user_id')
    createdAt = serializers.DateTimeField(source='created_at')

    class Meta:
        model = ReferralReward
        fields = ('id', 'referredUserId', 'rewardCoins', 'status', 'createdAt')


class ReferralOverviewSerializer(serializers.Serializer):
    referralCode = serializers.CharField(allow_null=True)
    rewards = ReferralRewardSerializer(many=True)


class ReferralApplySerializer(serializers.Serializer):
    code = serializers.CharField(max_length=32)


class ReferralsView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = ReferralOverviewSerializer

    @extend_schema(operation_id='referrals_overview', summary='Реферальный код и список приглашённых (+1000 монет)', responses={200: ReferralOverviewSerializer})
    def get(self, request):
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        rewards = ReferralReward.objects.filter(referrer=request.user).select_related('referred_user')[:limit]
        return Response({
            'referralCode': request.user.referral_code,
            'rewards': ReferralRewardSerializer(rewards, many=True).data,
        })


class ReferralApplyView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = ReferralApplySerializer

    @extend_schema(operation_id='referrals_apply', summary='Применить реферальный код пригласившего', request=ReferralApplySerializer, responses={201: ReferralRewardSerializer, 400: ErrorResponseSerializer, 404: ErrorResponseSerializer, 409: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request):
        ser = ReferralApplySerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        user = User.objects.select_for_update().get(pk=request.user.pk)
        code = ser.validated_data['code'].strip().upper()
        referrer = User.objects.filter(referral_code=code).first()
        if not referrer:
            return Response({'message': 'Реферальный код не найден'}, status=404)
        if referrer.pk == user.pk:
            return Response({'message': 'Нельзя использовать собственный код'}, status=400)
        if ReferralReward.objects.filter(referred_user=user).exists():
            return Response({'message': 'Реферальный код уже применён'}, status=409)
        user.referred_by = referrer
        user.save(update_fields=['referred_by', 'updated_at'])
        try:
            with transaction.atomic():
                rw = ReferralReward.objects.create(referrer=referrer, referred_user=user, reward_coins=1000)
        except IntegrityError:
            return Response({'message': 'Реферальный код уже применён'}, status=409)
        return Response(ReferralRewardSerializer(rw).data, status=status.HTTP_201_CREATED)


class ReferralApproveView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = ReferralRewardSerializer

    @extend_schema(operation_id='referrals_approve', summary='Подтвердить реферальную награду (+1000 монет пригласившему)', request=None, responses={200: ReferralRewardSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer, 409: ErrorResponseSerializer})
    @transaction.atomic
    def post(self, request, id: str):
        if not is_owner_or_curator(request.user):
            return Response({'message': 'Curator or Owner required'}, status=403)
        rw = ReferralReward.objects.select_for_update().filter(pk=id).first()
        if not rw:
            return Response({'message': 'Not found'}, status=404)
        if rw.status != ReferralStatus.PENDING:
            return Response({'message': 'Already processed'}, status=409)
        rw.status = ReferralStatus.APPROVED
        rw.approved_by = request.user
        rw.approved_at = timezone.now()
        rw.save(update_fields=['status', 'approved_by', 'approved_at'])
        ScoreAdjustment.objects.create(
            user=rw.referrer,
            admin=request.user,
            amount=rw.reward_coins,
            reason=f'Реферальный бонус за приглашение',
            month=max(1, rw.referrer.current_month or 1),
            counts_toward_score=False,
        )
        return Response(ReferralRewardSerializer(rw).data)


class StudentFeedbackSerializer(serializers.ModelSerializer):
    staffReply = serializers.CharField(source='staff_reply', read_only=True)
    createdAt = serializers.DateTimeField(source='created_at', read_only=True)

    class Meta:
        model = StudentFeedback
        fields = ('id', 'category', 'subject', 'message', 'status', 'staffReply', 'createdAt')
        read_only_fields = ('id', 'status', 'staffReply', 'createdAt')


class FeedbackReplySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=FeedbackStatus.choices, required=False)
    staffReply = serializers.CharField(required=False, allow_blank=True)


class FeedbackListView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = StudentFeedbackSerializer

    @extend_schema(operation_id='feedback_list', summary='Жалобы, предложения и заявки в менторы', responses={200: StudentFeedbackSerializer(many=True)})
    def get(self, request):
        limit, err = bounded_limit(request, default=100)
        if err:
            return Response({'message': err}, status=400)
        if get_active_role(request.user) in (RoleChoices.OWNER, RoleChoices.CURATOR):
            qs = StudentFeedback.objects.select_related('user').all()
        else:
            qs = StudentFeedback.objects.select_related('user').filter(user=request.user)
        return Response(StudentFeedbackSerializer(qs[:limit], many=True).data)

    @extend_schema(operation_id='feedback_create', summary='Отправить жалобу, предложение или заявку в менторы', request=StudentFeedbackSerializer, responses={201: StudentFeedbackSerializer, 400: ErrorResponseSerializer})
    def post(self, request):
        ser = StudentFeedbackSerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        fb = StudentFeedback.objects.create(
            user=request.user,
            category=d.get('category', FeedbackCategory.SUGGESTION),
            subject=d['subject'],
            message=d['message'],
        )
        return Response(StudentFeedbackSerializer(fb).data, status=status.HTTP_201_CREATED)


class FeedbackDetailView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = FeedbackReplySerializer

    @extend_schema(operation_id='feedback_reply', summary='Ответить на обращение (OWNER/CURATOR)', request=FeedbackReplySerializer, responses={200: StudentFeedbackSerializer, 403: ErrorResponseSerializer, 404: ErrorResponseSerializer})
    def patch(self, request, id: str):
        if not is_owner_or_curator(request.user):
            return Response({'message': 'Curator or Owner required'}, status=403)
        fb = StudentFeedback.objects.filter(pk=id).first()
        if not fb:
            return Response({'message': 'Not found'}, status=404)
        ser = FeedbackReplySerializer(data=request.data)
        if not ser.is_valid():
            return Response({'message': ser.errors}, status=400)
        d = ser.validated_data
        if 'status' in d:
            fb.status = d['status']
        if 'staffReply' in d:
            fb.staff_reply = d['staffReply']
        fb.updated_at = timezone.now()
        fb.save(update_fields=['status', 'staff_reply', 'updated_at'])
        return Response(StudentFeedbackSerializer(fb).data)
