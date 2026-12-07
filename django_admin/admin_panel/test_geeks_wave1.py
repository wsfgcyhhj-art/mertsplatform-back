from datetime import timedelta
from django.core.management import call_command
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from admin_panel.authentication import generate_tokens_for_user
from admin_panel.models import (
    AttendanceRecord,
    GeekCoinMonthAllowance,
    GeekCoinTransaction,
    GeekCoinTransactionType,
    Lesson,
    MentorAccount,
    Notification,
    RoleChoices,
    StudyGroup,
    Submission,
    SubmissionStatusChoices,
    Task,
    TelegramOutbox,
)
from admin_panel.test_support import clear_data, create_schema, create_user


class GeeksWave1Tests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        create_schema()

    def setUp(self):
        clear_data()
        self.g1 = StudyGroup.objects.create(name='grp-01', month=1)
        self.g2 = StudyGroup.objects.create(name='grp-02', month=2)

        self.owner = create_user(login='owner_u', role=RoleChoices.OWNER, name='Owner')
        self.curator = create_user(login='curator_u', role=RoleChoices.CURATOR, name='Curator')
        self.senior = create_user(login='senior_u', role=RoleChoices.SENIOR_MENTOR, name='Senior')
        self.mentor = create_user(
            login='mentor_u', role=RoleChoices.MENTOR, senior_mentor=self.senior, name='Mentor', telegram_chat_id='100500'
        )
        self.other_mentor = create_user(login='other_m', role=RoleChoices.MENTOR, name='OtherMentor')
        self.student = create_user(
            login='student_u', role=RoleChoices.STUDENT, study_group=self.g1, current_month=1, mentor=self.mentor, name='Student'
        )
        self.student2 = create_user(
            login='student2_u', role=RoleChoices.STUDENT, study_group=self.g2, current_month=2, name='Student2'
        )

    def _client(self, user):
        c = APIClient()
        access, _, _ = generate_tokens_for_user(user)
        c.credentials(HTTP_AUTHORIZATION='Bearer ' + access)
        return c

    def test_admin_url_path_throttle_and_idempotent_install(self):
        with override_settings(ADMIN_URL_PATH='merts-cp-94x7/'):
            c = APIClient()
            for _ in range(5):
                c.post('/merts-cp-94x7/login/', {'username': 'x', 'password': 'y'})
        call_command('install_platform_updates')
        call_command('install_platform_updates')

    def test_role_hierarchy_switch_and_permissions(self):
        c_owner = self._client(self.owner)
        c_curator = self._client(self.curator)
        c_senior = self._client(self.senior)
        c_mentor = self._client(self.mentor)

        me_cur = c_curator.get('/api/v1/users/me')
        self.assertEqual(me_cur.status_code, 200)
        self.assertEqual(me_cur.json()['availableRoles'], ['CURATOR', 'SENIOR_MENTOR', 'MENTOR', 'STUDENT'])

        # Valid switch down
        sw_ok = c_curator.post('/api/v1/auth/switch-role', {'role': 'MENTOR'}, format='json')
        self.assertEqual(sw_ok.status_code, 200)
        self.assertEqual(sw_ok.json()['activeRole'], 'MENTOR')
        # Switch back up to CURATOR (within own availableRoles)
        self.assertEqual(c_curator.post('/api/v1/auth/switch-role', {'role': 'CURATOR'}, format='json').status_code, 200)
        # Switch to OWNER forbidden for CURATOR
        self.assertEqual(c_curator.post('/api/v1/auth/switch-role', {'role': 'OWNER'}, format='json').status_code, 403)

        # CURATOR cannot demote OWNER or create OWNER
        self.assertEqual(
            c_curator.patch(f'/api/v1/admin/users/{self.owner.id}/role', {'role': 'STUDENT'}, format='json').status_code,
            403,
        )
        self.assertEqual(
            c_curator.post('/api/v1/admin/users', {'login': 'new_own', 'password': 'Strong-Pass-2026!', 'role': 'OWNER'}, format='json').status_code,
            403,
        )

        # SENIOR_MENTOR sees subordinate mentor in workspace/mentors, cannot payout
        mentors_resp = c_senior.get('/api/v1/workspace/mentors')
        self.assertEqual(mentors_resp.status_code, 200)
        ids = {m['id'] for m in mentors_resp.json()}
        self.assertIn(self.mentor.id, ids)
        self.assertNotIn(self.other_mentor.id, ids)

        # MENTOR cannot create tasks or groups
        self.assertEqual(
            c_mentor.post('/api/v1/tasks', {'title': 'T1', 'topic': 'Py', 'month': 1}, format='json').status_code,
            403,
        )
        self.assertEqual(
            c_mentor.post('/api/v1/workspace/groups', {'name': 'grp-03', 'month': 3}, format='json').status_code,
            403,
        )
        # OWNER can see all mentors
        self.assertEqual(c_owner.get('/api/v1/workspace/overview').status_code, 200)

    def test_geekcoin_monthly_limit_qr_transfer_and_payout(self):
        c_student = self._client(self.student)
        c_mentor = self._client(self.mentor)
        c_senior = self._client(self.senior)
        c_curator = self._client(self.curator)

        # Mentor gets account + QR token
        acc_resp = c_mentor.get('/api/v1/geekcoin/mentor/account')
        self.assertEqual(acc_resp.status_code, 200)
        qr_token = acc_resp.json()['account']['qrToken']
        self.assertTrue(qr_token.startswith('GC-'))

        # Student allowance = 4 per month
        st_cur = c_student.get('/api/v1/geekcoin/student/current')
        self.assertEqual(st_cur.status_code, 200)
        self.assertEqual(st_cur.json()['remainingTransfers'], 4)

        # Idempotent transfer
        t1 = c_student.post('/api/v1/geekcoin/transfer', {'qrToken': qr_token, 'amount': 200, 'idempotencyKey': 'k1'}, format='json')
        self.assertEqual(t1.status_code, 201)
        t1_dup = c_student.post('/api/v1/geekcoin/transfer', {'qrToken': qr_token, 'amount': 200, 'idempotencyKey': 'k1'}, format='json')
        self.assertEqual(t1_dup.status_code, 201)
        self.assertEqual(t1.json()['id'], t1_dup.json()['id'])

        # Self transfer forbidden
        self.assertEqual(
            c_mentor.post('/api/v1/geekcoin/transfer', {'qrToken': qr_token, 'amount': 200}, format='json').status_code,
            400,
        )

        # Use remaining 3 transfers
        for i in range(3):
            r = c_student.post('/api/v1/geekcoin/transfer', {'qrToken': qr_token, 'amount': 150, 'idempotencyKey': f'k_{i+2}'}, format='json')
            self.assertEqual(r.status_code, 201)

        # 5th transfer blocked
        r5 = c_student.post('/api/v1/geekcoin/transfer', {'qrToken': qr_token, 'amount': 200}, format='json')
        self.assertEqual(r5.status_code, 400)

        # Month rollover resets allowance (previous month unused expires)
        GeekCoinMonthAllowance.objects.filter(user=self.student).update(year_month='2020-01')
        st_new = c_student.get('/api/v1/geekcoin/student/current')
        self.assertEqual(st_new.json()['remainingTransfers'], 4)

        # Balance check: 200 + 3 * 150 = 650
        acc = MentorAccount.objects.get(mentor=self.mentor)
        self.assertEqual(acc.balance, 650)

        # SENIOR_MENTOR cannot payout
        self.assertEqual(
            c_senior.post(f'/api/v1/geekcoin/mentor/{self.mentor.id}/payout', {'amount': 100}, format='json').status_code,
            403,
        )

        # CURATOR partial payout 250 + payoutAll 400 -> balance 0
        p1 = c_curator.post(f'/api/v1/geekcoin/mentor/{self.mentor.id}/payout', {'amount': 250, 'comment': 'Аванс'}, format='json')
        self.assertEqual(p1.status_code, 200)
        self.assertEqual(p1.json()['account']['balance'], 400)

        p2 = c_curator.post(f'/api/v1/geekcoin/mentor/{self.mentor.id}/payout', {'payoutAll': True, 'comment': 'Остаток'}, format='json')
        self.assertEqual(p2.status_code, 200)
        self.assertEqual(p2.json()['account']['balance'], 0)
        self.assertEqual(p2.json()['account']['totalPaidOut'], 650)
        self.assertEqual(GeekCoinTransaction.objects.filter(mentor_account=acc, tx_type=GeekCoinTransactionType.PAYOUT).count(), 2)
        self.assertGreaterEqual(Notification.objects.filter(user=self.mentor, kind='GEEKCOIN_PAYOUT').count(), 2)
        self.assertGreaterEqual(TelegramOutbox.objects.filter(chat_id='100500').count(), 2)

    def test_tabel_discount_schedule_qr_help_and_ai_check(self):
        c_student = self._client(self.student)
        c_mentor = self._client(self.mentor)
        c_curator = self._client(self.curator)

        # Create 8 tasks with score 10 accepted -> 80 hw points
        for i in range(1, 9):
            t = Task.objects.create(title=f'T{i}', topic='Py', month=1, order=i, max_score=10)
            Submission.objects.create(
                user=self.student, task=t, solution_link=f'https://github.com/u/r{i}',
                status=SubmissionStatusChoices.ACCEPTED, score=10,
                ai_feedback='<script>alert(1)</script> Хорошо' if i == 1 else None,
            )
            c_mentor.post('/api/v1/tabel/attendance', {'userId': self.student.id, 'month': 1, 'lessonNumber': i, 'status': '1'}, format='json')

        c_mentor.post('/api/v1/tabel/standup', {'userId': self.student.id, 'month': 1, 'score': 8}, format='json')
        c_mentor.post('/api/v1/tabel/control-works', {'userId': self.student.id, 'month': 1, 'workNumber': 1, 'score': 48, 'comment': 'Ok'}, format='json')
        c_mentor.post('/api/v1/tabel/control-works', {'userId': self.student.id, 'month': 1, 'workNumber': 2, 'score': 49, 'comment': 'Good'}, format='json')

        tabel = c_student.get('/api/v1/tabel?month=1')
        self.assertEqual(tabel.status_code, 200)
        m1 = tabel.json()['months'][0]
        self.assertEqual(m1['homework']['total'], 80)
        self.assertEqual(m1['homework']['standUp'], 8)
        self.assertEqual(m1['controlWorks']['total'], 97)
        self.assertEqual(m1['attendance']['total'], 8)
        self.assertEqual(m1['discountSom'], 5000)

        # AI check tab XSS escaping
        first_task = Task.objects.get(month=1, order=1)
        ai_resp = c_student.post(f'/api/v1/tasks/{first_task.id}/ai-check', {}, format='json')
        self.assertEqual(ai_resp.status_code, 200)
        self.assertIn('&lt;script&gt;', ai_resp.json()['feedbackEscaped'])
        self.assertNotIn('<script>', ai_resp.json()['feedbackEscaped'])

        # Schedule + QR checkin for lesson 1 in month 2
        sch = c_curator.post('/api/v1/schedule', {
            'groupId': self.g1.id, 'title': 'Урок 1', 'month': 2, 'lessonNumber': 1,
            'startsAt': (timezone.now() + timedelta(hours=2)).isoformat(),
            'room': '204', 'floor': '2', 'lessonType': 'OFFLINE',
        }, format='json')
        self.assertEqual(sch.status_code, 201)
        sch_qr = sch.json()['qrToken']
        chk = c_student.post('/api/v1/schedule/qr-checkin', {'qrToken': sch_qr}, format='json')
        self.assertEqual(chk.status_code, 200)
        self.assertTrue(AttendanceRecord.objects.filter(user=self.student, month=2, lesson_number=1, marked_via_qr=True).exists())

        # Help request -> claim -> resolve with GeekCoins
        hr = c_student.post('/api/v1/help-requests', {'title': 'Ошибка миграции', 'description': 'Помогите', 'rewardAmount': 250}, format='json')
        self.assertEqual(hr.status_code, 201)
        hr_id = hr.json()['id']
        self.assertEqual(c_mentor.post(f'/api/v1/help-requests/{hr_id}/claim', {}, format='json').status_code, 200)
        res = c_student.post(f'/api/v1/help-requests/{hr_id}/resolve', {'payGeekCoins': True, 'amount': 250}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['status'], 'RESOLVED')
        self.assertEqual(MentorAccount.objects.get(mentor=self.mentor).balance, 250)

    def test_p2_p3_assistant_notifications_chats_quiz_docs_referrals_feedback(self):
        c_student = self._client(self.student)
        c_student2 = self._client(self.student2)
        c_curator = self._client(self.curator)
        c_mentor = self._client(self.mentor)

        # Assistant
        conv = c_student.post('/api/v1/assistant/chats', {'title': 'Учёба'}, format='json')
        self.assertEqual(conv.status_code, 201)
        ask = c_student.post(f"/api/v1/assistant/chats/{conv.json()['id']}/messages", {'message': 'Когда урок и какая скидка?'}, format='json')
        self.assertEqual(ask.status_code, 201)
        self.assertTrue(len(ask.json()['assistantMessage']['sources']) >= 1)

        # Chats isolation
        room = c_student.post('/api/v1/chats', {'name': 'Ментор', 'isGroup': False, 'peerUserId': self.mentor.id}, format='json')
        self.assertEqual(room.status_code, 201)
        rid = room.json()['id']
        self.assertEqual(c_mentor.post(f'/api/v1/chats/{rid}/messages', {'content': 'Привет!'}, format='json').status_code, 201)
        self.assertEqual(c_student2.get(f'/api/v1/chats/{rid}/messages').status_code, 403)

        # Quiz (does not leak correct_index)
        lesson = Lesson.objects.create(title='L1', video_link='https://youtu.be/abc', group_number='grp-01', month=1, order=1)
        qz = c_curator.post(f'/api/v1/lessons/{lesson.id}/quiz', {
            'title': 'Тест 1', 'passingScore': 50,
            'questions': [{'order': 1, 'question': '2+2?', 'options': ['3', '4'], 'correctIndex': 1}],
        }, format='json')
        self.assertEqual(qz.status_code, 201)
        qz_get = c_student.get(f'/api/v1/lessons/{lesson.id}/quiz')
        self.assertNotIn('correctIndex', str(qz_get.json()))
        qz_sub = c_student.post(f'/api/v1/lessons/{lesson.id}/quiz/submit', {'answers': [1]}, format='json')
        self.assertEqual(qz_sub.json()['score'], 100)
        self.assertTrue(qz_sub.json()['passed'])

        # Documents
        doc = c_curator.post('/api/v1/profile/documents', {
            'userId': self.student.id, 'docType': 'CERTIFICATE', 'title': 'Сертификат 1', 'fileUrl': '/api/v1/media/c1',
        }, format='json')
        self.assertEqual(doc.status_code, 201)
        self.assertEqual(len(c_student.get('/api/v1/profile/documents').json()), 1)

        # Referrals (+1000 coins on approve, duplicate blocked)
        app = c_student2.post('/api/v1/referrals/apply', {'code': self.student.referral_code}, format='json')
        self.assertEqual(app.status_code, 201)
        self.assertEqual(c_student2.post('/api/v1/referrals/apply', {'code': self.student.referral_code}, format='json').status_code, 409)
        self.assertEqual(c_curator.post(f"/api/v1/referrals/{app.json()['id']}/approve", {}, format='json').status_code, 200)

        # Feedback
        fb = c_student.post('/api/v1/feedback', {'category': 'SUGGESTION', 'subject': 'Идея', 'message': 'Добавить тёмную тему'}, format='json')
        self.assertEqual(fb.status_code, 201)
        self.assertEqual(
            c_curator.patch(f"/api/v1/feedback/{fb.json()['id']}", {'status': 'REVIEWED', 'staffReply': 'Принято'}, format='json').status_code,
            200,
        )
