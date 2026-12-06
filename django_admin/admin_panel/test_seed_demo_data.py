from collections import Counter
from datetime import time
from io import StringIO
from unittest import skipUnless
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from admin_panel.models import (
    Achievement, Lesson, ShopOrder, ShopProduct, StudyGroup, Submission,
    Task, TelegramOutbox, User, UserAchievement,
)
from admin_panel.services.shop_service import shop_balance
from admin_panel.test_support import clear_data, create_schema


@override_settings(TELEGRAM_OUTBOX_EAGER=True)
class SeedDemoDataTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        create_schema()

    def setUp(self):
        clear_data()
        call_command('install_shop', missing_only=True, stdout=StringIO())

    def test_content_is_visible_and_seed_is_idempotent(self):
        Achievement.objects.create(code='WELCOME', title='Начало пути')
        real_student = User.objects.create(login='existing-student', group_number='js-01', current_month=1)
        with StringIO() as output:
            call_command('seed_demo_data', stdout=output)
            self.assertIn('24 submissions', output.getvalue())

        self.assertEqual(User.objects.count(), 13)
        self.assertEqual(StudyGroup.objects.count(), 2)
        self.assertEqual(Lesson.objects.count(), 8)
        self.assertEqual(Task.objects.filter(is_bonus=True).count(), 2)
        deadlines = Task.objects.values_list('deadline', flat=True)
        self.assertEqual({deadline.astimezone(ZoneInfo('Asia/Bishkek')).time() for deadline in deadlines},
                         {time(23, 59)})
        self.assertEqual(Counter(Submission.objects.values_list('status', flat=True)),
                         {'ACCEPTED': 16, 'REVISION': 4, 'IN_REVIEW': 4})
        self.assertEqual(Submission.objects.exclude(ai_feedback='').count(), 24)
        self.assertEqual(UserAchievement.objects.count(), 12)
        self.assertFalse(TelegramOutbox.objects.exists())

        stocks = ShopProduct.objects.filter(item_type='PHYSICAL').values_list('stock', flat=True)
        self.assertEqual(Counter(stocks), {0: 1, 3: 4, 7: 4, 12: 3})
        self.assertEqual(set(ShopProduct.objects.exclude(item_type='PHYSICAL').values_list('stock', flat=True)), {999})

        student = User.objects.get(login='merts-demo-01')
        self.assertGreater(shop_balance(student)['availableCoins'], 0)
        self.assertEqual(set(student.shop_orders.values_list('status', flat=True)), {'PENDING', 'COMPLETED'})
        self.assertFalse(real_student.shop_orders.exists())

        client = APIClient()
        client.force_authenticate(student)
        self.assertEqual(len(client.get('/api/v1/lessons?month=all').json()['lessons']), 8)
        self.assertEqual(client.get('/api/v1/tasks?month=2&limit=20').json()['total'], 4)
        groups = {group['groupNumber']: group for group in client.get('/api/v1/leaderboard/groups').json()}
        self.assertEqual([groups[key]['activeStudentsCount'] for key in ('demo-01', 'lab-01')], [6, 6])

        task = Task.objects.order_by('month', 'order').first()
        deadline = task.deadline
        product = student.shop_orders.first().product
        ShopProduct.objects.filter(pk=product.pk).update(stock=2)
        with StringIO() as output:
            call_command('seed_demo_data', stdout=output)
            self.assertIn('0 submissions, 0 awards, 0 orders', output.getvalue())
        product.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(product.stock, 2)
        self.assertEqual(task.deadline, deadline)
        self.assertEqual(ShopOrder.objects.count(), 2)
        self.assertFalse(TelegramOutbox.objects.exists())

    def test_missing_product_rolls_back_new_records(self):
        ShopProduct.objects.filter(title='Футболка Geeks').delete()

        with self.assertRaisesMessage(CommandError, 'physical shop catalog is incomplete'):
            call_command('seed_demo_data', stdout=StringIO())

        for model in (User, StudyGroup, Lesson, Task, Submission, ShopOrder, TelegramOutbox):
            self.assertFalse(model.objects.exists(), model.__name__)

    @skipUnless(connection.vendor == 'postgresql', 'PostgreSQL native enum compatibility')
    def test_supports_legacy_postgres_enum_columns(self):
        with transaction.atomic():
            call_command('install_security', stdout=StringIO())
            with connection.cursor() as cursor:
                cursor.execute('DROP INDEX submission_active_unique, submission_accepted_unique')
                cursor.execute("CREATE TYPE seed_test_role AS ENUM ('ADMIN', 'STUDENT')")
                cursor.execute("CREATE TYPE seed_test_status AS ENUM ('SENT', 'IN_REVIEW', 'REVISION', 'ACCEPTED')")
                cursor.execute('ALTER TABLE "User" ALTER COLUMN role TYPE seed_test_role USING role::seed_test_role')
                cursor.execute('ALTER TABLE "Submission" ALTER COLUMN status TYPE seed_test_status '
                               'USING status::seed_test_status')
            call_command('install_security', stdout=StringIO())

            call_command('seed_demo_data', stdout=StringIO())
            self.assertEqual(User.objects.filter(role='STUDENT').count(), 12)
            self.assertEqual(Submission.objects.filter(status='ACCEPTED').count(), 16)
            self.assertFalse(TelegramOutbox.objects.exists())
            transaction.set_rollback(True)
