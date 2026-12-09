import ast
import pathlib
import re

from django.conf import settings
from django.contrib.auth.models import User as DjangoAdminUser
from django.test import TestCase
from django.utils import translation
from django.utils.translation import gettext as _


from admin_panel.test_support import create_schema


CYR_RE = re.compile(r'[А-Яа-яЁё]')


class AdminI18nTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        create_schema()
        super().setUpClass()

    def setUp(self):
        self.admin_user = DjangoAdminUser.objects.create_superuser(
            username='i18n_admin',
            email='i18n@example.com',
            password='Strong-Admin-Password-2026!',
        )
        self.enterContext(self.settings(PLATFORM_OWNER_ADMIN_ID=str(self.admin_user.pk)))

    def test_admin_defaults_to_russian_even_with_english_accept_language(self):
        resp = self.client.get('/admin/login/', HTTP_ACCEPT_LANGUAGE='en-US,en;q=0.9')
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode('utf-8')
        self.assertIn('lang="ru"', body)
        self.assertIn('С возвращением в', body)
        self.assertNotIn('Welcome back to', body)

    def test_admin_index_russian_has_no_raw_unfold_or_model_english(self):
        self.client.force_login(self.admin_user)
        resp = self.client.get('/admin/', HTTP_ACCEPT_LANGUAGE='en-US,en;q=0.9')
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode('utf-8')
        self.assertIn('lang="ru"', body)
        self.assertIn('Радар отстающих (риск выгорания)', body)
        self.assertIn('Учебные группы', body)
        self.assertIn('Очередь Telegram', body)
        self.assertIn('Транзакции GeekCoin', body)
        self.assertIn('Регламент скидок', body)
        self.assertIn('Расписание занятий', body)
        self.assertIn('Запросы помощи', body)
        self.assertIn('Документы студентов', body)
        self.assertIn('Обратная связь студентов', body)
        for forbidden in (
            'All applications',
            'Search apps and models...',
            'telegram outboxs',
            'geek coin transactions',
            'discount regulations',
            'schedule sessions',
            'help requests',
            'student documents',
            'student feedbacks',
        ):
            self.assertNotIn(forbidden, body)

    def test_language_switch_to_english_and_back_to_russian(self):
        self.client.force_login(self.admin_user)

        # Switch to English via Django set_language under /admin/i18n/setlang/
        resp_set = self.client.post('/admin/i18n/setlang/', {'language': 'en', 'next': '/admin/'})
        self.assertEqual(resp_set.status_code, 302)
        self.assertEqual(resp_set.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'en')

        resp_en = self.client.get('/admin/')
        self.assertEqual(resp_en.status_code, 200)
        body_en = resp_en.content.decode('utf-8')
        self.assertIn('lang="en"', body_en)
        self.assertIn('Burnout Radar (At-Risk Students)', body_en)
        self.assertIn('Study Groups', body_en)
        self.assertIn('Homework Review', body_en)
        self.assertIn('Telegram Outbox', body_en)
        self.assertNotIn('Радар отстающих', body_en)
        self.assertNotIn('Учебные группы', body_en)

        # Check key changelist pages render in English
        for url, expected in (
            ('/admin/admin_panel/studygroup/', 'Study Groups'),
            ('/admin/admin_panel/submission/', 'Homework Review'),
            ('/admin/admin_panel/user/', 'Users'),
            ('/admin/admin_panel/telegramoutbox/', 'Telegram Outbox'),
            ('/admin/admin_panel/geekcointransaction/', 'GeekCoin Transactions'),
        ):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertIn(expected, r.content.decode('utf-8'), url)

        # Switch back to Russian
        resp_ru_set = self.client.post('/admin/i18n/setlang/', {'language': 'ru', 'next': '/admin/'})
        self.assertEqual(resp_ru_set.status_code, 302)
        self.assertEqual(resp_ru_set.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'ru')

        resp_ru = self.client.get('/admin/')
        self.assertEqual(resp_ru.status_code, 200)
        self.assertIn('lang="ru"', resp_ru.content.decode('utf-8'))
        self.assertIn('Учебные группы', resp_ru.content.decode('utf-8'))

    def test_en_and_ru_catalog_completeness(self):
        root = pathlib.Path(settings.BASE_DIR)
        msgids = set()
        for py_rel in ('config/settings.py', 'admin_panel/apps.py', 'admin_panel/models.py', 'admin_panel/admin.py'):
            tree = ast.parse((root / py_rel).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ('_', '_t', 'gettext', 'gettext_lazy'):
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        if CYR_RE.search(node.args[0].value):
                            msgids.add(node.args[0].value)

        with translation.override('en'):
            missing_en = [s for s in sorted(msgids) if _(s) == s]
        self.assertEqual(missing_en, [], f'Missing EN translations: {missing_en[:10]}')

        with translation.override('ru'):
            for key in ('All applications', 'Search apps and models...', 'Welcome back to', 'Dark', 'Light', 'System', 'Apply Filters', 'Reset filters'):
                self.assertNotEqual(_(key), key, f'Missing RU Unfold translation for {key!r}')

    def test_ajax_setlang_returns_translated_html_for_in_place_sync(self):
        self.client.force_login(self.admin_user)
        resp_en = self.client.post(
            '/admin/i18n/setlang/',
            {'language': 'en', 'next': '/admin/'},
            follow=True,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_en.status_code, 200)
        self.assertIn('text/html', resp_en['Content-Type'])
        body_en = resp_en.content.decode('utf-8')
        self.assertIn('lang="en"', body_en)
        self.assertIn('Study Groups', body_en)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'en')

        resp_ru = self.client.post(
            '/admin/i18n/setlang/',
            {'language': 'ru', 'next': '/admin/'},
            follow=True,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_ru.status_code, 200)
        body_ru = resp_ru.content.decode('utf-8')
        self.assertIn('lang="ru"', body_ru)
        self.assertIn('Учебные группы', body_ru)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'ru')

        js_path = pathlib.Path(settings.BASE_DIR) / 'admin_panel/static/admin_panel/theme_init.js'
        js_src = js_path.read_text(encoding='utf-8')
        self.assertIn('/i18n/setlang/', js_src)
        self.assertIn('DOMParser', js_src)
