from io import StringIO
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings

from admin_panel.models import (
    Lesson, StudyGroup, Submission, TelegramOutbox, User,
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

    def test_conflicting_login_rolls_back_the_entire_seed(self):
        User.objects.create(login='demo_alex')
        with patch.dict('os.environ', {'MERTS_DEMO_PASSWORD': 'Local-Demo-Password!'}):
            with self.assertRaises(CommandError):
                call_command('seed_demo_data', stdout=StringIO())
        self.assertEqual(User.objects.count(), 1)
        self.assertFalse(StudyGroup.objects.exists())
        self.assertFalse(Lesson.objects.exists())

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

            with patch.dict('os.environ', {'MERTS_DEMO_PASSWORD': 'Local-Demo-Password!'}):
                call_command('seed_demo_data', stdout=StringIO())
            self.assertEqual(User.objects.filter(role='STUDENT').count(), 8)
            self.assertEqual(Submission.objects.filter(status='ACCEPTED').count(), 16)
            self.assertFalse(TelegramOutbox.objects.exists())
            transaction.set_rollback(True)
