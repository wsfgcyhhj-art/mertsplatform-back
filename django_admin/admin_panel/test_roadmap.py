from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.urls import reverse
from rest_framework.test import APIClient

from admin_panel.models import Lesson, LessonCompletion, SkillStatusOverride, User
from admin_panel.test_support import clear_data, create_schema


class RoadmapTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        create_schema()

    def setUp(self):
        clear_data()
        self.student = User.objects.create(login='roadmap-student', group_number='js-01', current_month=4)
        self.first = Lesson.objects.create(title='Старт', group_number='ALL', month=1)
        self.later = Lesson.objects.create(title='DOM', group_number='JS-01', month=3)
        self.foreign = Lesson.objects.create(title='Другая группа', group_number='py-01', month=4)
        Lesson.objects.create(title='Будущий месяц', group_number='js-01', month=5)
        self.api = APIClient()
        self.api.force_authenticate(self.student)

    def test_fallback_and_month_switch_preserve_curriculum_access(self):
        response = self.api.get('/api/v1/roadmap')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual((data['month'], data['activeMonth'], data['availableMonths']), (3, 3, [1, 3]))
        self.assertEqual(data['branches'][0]['nodes'][0]['lessonId'], self.later.pk)
        data = self.api.get('/api/v1/roadmap', {'month': 1}).json()
        self.assertEqual(data['branches'][0]['nodes'][0]['lessonId'], self.first.pk)
        self.assertEqual(self.api.get('/api/v1/roadmap', {'month': 5}).status_code, 400)
        self.assertEqual(self.api.get('/api/v1/roadmap', {'month': 'invalid'}).status_code, 400)
        self.assertEqual(self.api.post(f'/api/v1/lessons/{self.first.pk}/complete').status_code, 204)
        self.assertTrue(LessonCompletion.objects.filter(user=self.student, lesson=self.first).exists())
        self.assertEqual(self.api.post(f'/api/v1/lessons/{self.foreign.pk}/complete').status_code, 404)

    def test_admin_controls_are_per_student_and_reset_to_automatic_progress(self):
        owner = get_user_model().objects.create_superuser(username='roadmap-owner')
        self.client.force_login(owner)
        url = reverse('admin:admin_panel_user_change', args=[self.student.pk])
        with self.settings(PLATFORM_OWNER_ADMIN_ID=str(owner.pk)):
            self.assertContains(self.client.get(url), 'Карта навыков студента')
            self.assertEqual(self.client.post(url, {'skill_action': f'LOCKED:{self.later.pk}'}).status_code, 302)
            self.assertEqual(self.api.post(f'/api/v1/lessons/{self.later.pk}/complete').status_code, 409)
            self.assertEqual(self.client.post(url, {'skill_action': f'ACTIVE:{self.later.pk}'}).status_code, 302)
            self.assertEqual(self.api.post(f'/api/v1/lessons/{self.later.pk}/complete').status_code, 204)
            self.assertEqual(SkillStatusOverride.objects.get(user=self.student, lesson=self.later).status, 'COMPLETED')
            self.assertEqual(self.client.post(url, {'skill_action': f'ACTIVE:{self.foreign.pk}'}).status_code, 404)
            self.assertEqual(self.client.post(url, {'skill_action': 'RECALCULATE'}).status_code, 302)
        self.assertFalse(SkillStatusOverride.objects.exists())
        self.assertEqual(self.api.get('/api/v1/roadmap').json()['branches'][0]['nodes'][0]['status'], 'COMPLETED')
        self.assertEqual(self.client.post(url, {'skill_action': f'LOCKED:{self.later.pk}'}).status_code, 403)
