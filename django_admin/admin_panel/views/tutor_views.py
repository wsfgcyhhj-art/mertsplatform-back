from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from admin_panel.models import RoleChoices
from admin_panel.serializers import MessageResponseSerializer
from admin_panel.services.ai_review_service import ai_api_key
from admin_panel.services.learning_service import visible_lessons
from admin_panel.services.tutor_service import TutorUnavailable, ask_tutor, remaining_today, reserve_question
from admin_panel.throttles import TutorThrottle


class TutorQuestionSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=2000)
    codeSnippet = serializers.CharField(max_length=4000, required=False, default='', allow_blank=True, trim_whitespace=False)


class TutorQuotaSerializer(serializers.Serializer):
    remainingToday = serializers.IntegerField()


class TutorReplySerializer(TutorQuotaSerializer):
    reply = serializers.CharField()


class TutorErrorSerializer(MessageResponseSerializer):
    remainingToday = serializers.IntegerField(required=False)


class TutorQuotaView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(summary='Остаток вопросов к AI-наставнику', responses={200: TutorQuotaSerializer, 403: MessageResponseSerializer})
    def get(self, request):
        if request.user.role != RoleChoices.STUDENT:
            return Response({'message': 'Наставник доступен студентам.'}, status=403)
        return Response({'remainingToday': remaining_today(request.user)})


class TutorAskView(APIView):
    permission_classes = (IsAuthenticated,)
    throttle_classes = (TutorThrottle,)

    @extend_schema(summary='Задать вопрос о видеоуроке', request=TutorQuestionSerializer,
                   responses={200: TutorReplySerializer, 400: MessageResponseSerializer, 403: MessageResponseSerializer,
                              404: MessageResponseSerializer, 429: TutorErrorSerializer, 503: TutorErrorSerializer})
    def post(self, request, lesson_id):
        student = request.user
        if student.role != RoleChoices.STUDENT:
            return Response({'message': 'Наставник доступен студентам.'}, status=403)
        lesson = visible_lessons(student).filter(pk=lesson_id).first()
        if lesson is None:
            return Response({'message': 'Урок недоступен.'}, status=404)
        serializer = TutorQuestionSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({'message': 'Введите вопрос до 2000 символов и фрагмент кода до 4000 символов.'}, status=400)
        api_key = ai_api_key()
        if not api_key:
            return Response({'message': 'AI-наставник временно недоступен.'}, status=503)
        remaining = reserve_question(student)
        if remaining is None:
            return Response({'message': 'Сегодня использованы все 20 вопросов. Новый лимит откроется в полночь по Бишкеку.',
                             'remainingToday': 0}, status=429)
        data = serializer.validated_data
        try:
            reply = ask_tutor(api_key=api_key, student=student, lesson=lesson, message=data['message'],
                              code_snippet=data['codeSnippet'])
        except TutorUnavailable:
            return Response({'message': 'AI-наставник временно недоступен. Попробуйте позже.',
                             'remainingToday': remaining}, status=503)
        return Response({'reply': reply, 'remainingToday': remaining})
