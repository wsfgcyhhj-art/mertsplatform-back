import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from django.templatetags.static import static
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env_file(BASE_DIR / '.env')
_load_env_file(BASE_DIR.parent / '.env')
_load_env_file(BASE_DIR.parent / '.env.local')

import sys
import secrets
from django.core.exceptions import ImproperlyConfigured
TESTING = 'test' in sys.argv
SECRET_KEY = secrets.token_urlsafe(64) if TESTING else os.getenv("SECRET_KEY", "")
if len(SECRET_KEY) < 50 or SECRET_KEY.startswith('django-insecure-'):
    raise ImproperlyConfigured('Set SECRET_KEY to a random secret of at least 50 characters.')
DEBUG = False if TESTING else os.getenv('DEBUG', 'False').lower() in ('true', '1')
ALLOWED_HOSTS = [v.strip() for v in os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',') if v.strip()]
if TESTING:
    ALLOWED_HOSTS.append('testserver')
RENDER_EXTERNAL_HOSTNAME = os.getenv('RENDER_EXTERNAL_HOSTNAME', '')
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
FRONTEND_URL = os.getenv('FRONTEND_URL', 'http://localhost:5173' if DEBUG or TESTING else '').rstrip('/')
BACKEND_PUBLIC_URL = os.getenv('BACKEND_PUBLIC_URL', '').strip().rstrip('/')
TELEGRAM_BOT_USERNAME = os.getenv('TELEGRAM_BOT_USERNAME', 'MertsPlatform_bot').strip().lstrip('@') or 'MertsPlatform_bot'
TELEGRAM_BOT_URL = f'https://t.me/{TELEGRAM_BOT_USERNAME}'

_raw_admin_path = os.getenv('ADMIN_URL_PATH', 'admin/').strip().strip('/')
if not re.fullmatch(r'[A-Za-z0-9_-]{3,64}', _raw_admin_path):
    raise ImproperlyConfigured('ADMIN_URL_PATH must be a safe URL slug (3-64 chars: A-Za-z0-9_-).')
ADMIN_URL_PATH = f'{_raw_admin_path}/'


def _parse_origins(raw: str) -> list[str]:
    items = [v.strip().rstrip('/') for v in raw.split(',') if v.strip()]
    if FRONTEND_URL.startswith(('http://', 'https://')):
        items.append(FRONTEND_URL)
    return list(dict.fromkeys(items))


CSRF_TRUSTED_ORIGINS = _parse_origins(os.getenv('CSRF_TRUSTED_ORIGINS', ''))
CORS_ALLOWED_ORIGINS = _parse_origins(os.getenv('CORS_ALLOWED_ORIGINS', ''))
LOCAL_FRONTEND_ORIGIN_RE = r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"
CORS_ALLOWED_ORIGIN_REGEXES = [LOCAL_FRONTEND_ORIGIN_RE] if DEBUG else []
SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', str(not DEBUG)).lower() in ('true', '1')
CSRF_COOKIE_SECURE = os.getenv('CSRF_COOKIE_SECURE', str(not DEBUG)).lower() in ('true', '1')
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax' if DEBUG or not CSRF_COOKIE_SECURE else 'None'
SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', str(not (TESTING or DEBUG))).lower() in ('true', '1')
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
# Enable only behind a proxy that strips client-supplied forwarding headers.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https') if os.getenv('TRUST_HTTPS_PROXY', '1') == '1' else None
SECURE_REFERRER_POLICY = 'same-origin'

INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    "drf_spectacular",
    "django_filters",
    "admin_panel",
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'admin_panel.locale_middleware.AdminDefaultRuLocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'admin_panel.security_logging.SecurityLoggingMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'admin_panel.admin_schema.AdminSchemaGuard',
    'admin_panel.throttles.AdminLoginThrottleMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

import sys

database_url = os.getenv('TEST_DATABASE_URL') if TESTING else os.getenv('DATABASE_URL', '')
database_parts = urlsplit(database_url or '')
database_requires_ssl = (
    database_parts.hostname not in ('db', 'localhost', '127.0.0.1')
    and 'sslmode' not in parse_qs(database_parts.query, keep_blank_values=True)
)

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    } if TESTING and not os.getenv('TEST_DATABASE_URL') else dj_database_url.parse(
        database_url,
        conn_max_age=600,
        conn_health_checks=True,
        ssl_require=database_requires_ssl
    )
}

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'merts-test-cache',
    } if TESTING else {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'django_cache',
        'OPTIONS': {
            'MAX_ENTRIES': 2000,
            'CULL_FREQUENCY': 4,
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
        'OPTIONS': {'user_attributes': ('login', 'name', 'username', 'first_name', 'last_name', 'email')},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 8},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

LANGUAGE_CODE = 'ru'

LANGUAGES = [
    ('ru', 'Русский'),
    ('en', 'English'),
]

LOCALE_PATHS = [BASE_DIR / 'locale']

LANGUAGE_COOKIE_NAME = 'django_language'
LANGUAGE_COOKIE_SECURE = SESSION_COOKIE_SECURE
LANGUAGE_COOKIE_SAMESITE = 'Lax'
LANGUAGE_COOKIE_HTTPONLY = True

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

UNFOLD = {
    "SITE_TITLE": _("MertsPlatform Admin"),
    "SITE_HEADER": _("MertsPlatform Control Center"),
    "SITE_SUBHEADER": _("Управление платформой и проверка ДЗ"),
    "SHOW_LANGUAGES": True,
    "LANGUAGE_FLAGS": {
        "ru": "🇷🇺",
        "en": "🇬🇧",
    },
    "SITE_ICON": {
        "light": lambda request: static("admin_panel/favicon.svg"),
        "dark": lambda request: static("admin_panel/favicon.svg"),
    },
    "SITE_FAVICON": {
        "light": lambda request: static("admin_panel/favicon.svg"),
        "dark": lambda request: static("admin_panel/favicon.svg"),
    },
    "SITE_FAVICONS": [
        {
            "rel": "icon",
            "sizes": "any",
            "type": "image/svg+xml",
            "href": lambda request: static("admin_panel/favicon.svg"),
        },
        {
            "rel": "icon",
            "sizes": "32x32",
            "type": "image/png",
            "href": lambda request: static("admin_panel/favicon-32x32.png"),
        },
        {
            "rel": "icon",
            "sizes": "16x16",
            "type": "image/png",
            "href": lambda request: static("admin_panel/favicon-16x16.png"),
        },
        {
            "rel": "apple-touch-icon",
            "sizes": "180x180",
            "type": "image/png",
            "href": lambda request: static("admin_panel/apple-touch-icon.png"),
        },
        {
            "rel": "shortcut icon",
            "type": "image/x-icon",
            "href": lambda request: static("admin_panel/favicon.ico"),
        },
    ],
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "DASHBOARD_CALLBACK": "admin_panel.admin.dashboard_callback",
    # Оставляем THEME=None в самом движке Unfold, чтобы рендерился встроенный переключатель Light/Dark/System,
    # а скрипт theme_init.js автоматически включает темную тему по умолчанию и добавляет кнопку в шапку!
    "THEME": None,
    "STYLES": [
        lambda request: static("admin_panel/custom.css"),
    ],
    "SCRIPTS": [
        lambda request: static("admin_panel/theme_init.js"),
    ],
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": True,
        "navigation": [
            {
                "title": _("Учебный процесс и ДЗ"),
                "separator": True,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Учебные группы"),
                        "icon": "school",
                        "link": reverse_lazy("admin:admin_panel_studygroup_changelist"),
                    },
                    {
                        "title": _("Проверка ДЗ"),
                        "icon": "fact_check",
                        "link": reverse_lazy("admin:admin_panel_submission_changelist"),
                    },
                    {
                        "title": _("Видеоуроки"),
                        "icon": "smart_display",
                        "link": reverse_lazy("admin:admin_panel_lesson_changelist"),
                    },
                    {
                        "title": _("Учебные задания"),
                        "icon": "assignment",
                        "link": reverse_lazy("admin:admin_panel_task_changelist"),
                    },
                ],
            },
            {
                "title": _("Хакатоны"),
                "separator": True,
                "items": [
                    {"title": _("Хакатоны"), "icon": "emoji_events",
                     "link": reverse_lazy("admin:admin_panel_hackathon_changelist")},
                    {"title": _("Команды"), "icon": "groups",
                     "link": reverse_lazy("admin:admin_panel_hackathonteam_changelist")},
                    {"title": _("Судейство"), "icon": "fact_check",
                     "link": reverse_lazy("admin:admin_panel_hackathonsubmission_changelist")},
                ],
            },
            {
                "title": _("Магазин мерча"),
                "separator": True,
                "items": [
                    {
                        "title": _("Магазин мерча (Товары)"),
                        "icon": "storefront",
                        "link": reverse_lazy("admin:admin_panel_shopproduct_changelist"),
                    },
                    {
                        "title": _("Заказы мерча"),
                        "icon": "shopping_bag",
                        "link": reverse_lazy("admin:admin_panel_shoporder_changelist"),
                    },
                ],
            },
            {
                "title": _("Студенты и Геймификация"),
                "separator": True,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Пользователи"),
                        "icon": "group",
                        "link": reverse_lazy("admin:admin_panel_user_changelist"),
                    },
                    {
                        "title": _("Бонусы и штрафы"),
                        "icon": "leaderboard",
                        "link": reverse_lazy("admin:admin_panel_scoreadjustment_changelist"),
                    },
                    {
                        "title": _("Каталог ачивок"),
                        "icon": "emoji_events",
                        "link": reverse_lazy("admin:admin_panel_achievement_changelist"),
                    },
                    {
                        "title": _("Выданные ачивки"),
                        "icon": "military_tech",
                        "link": reverse_lazy("admin:admin_panel_userachievement_changelist"),
                    },
                    {
                        "title": _("Архив рейтинга по месяцам"),
                        "icon": "inventory_2",
                        "link": reverse_lazy("admin:admin_panel_monthlyscorearchive_changelist"),
                    },
                    {
                        "title": _("Медиа-хранилище (PostgreSQL)"),
                        "icon": "perm_media",
                        "link": reverse_lazy("admin:admin_panel_mediaasset_changelist"),
                    },
                ],
            },
            {
                "title": _("Академия и Поддержка"),
                "separator": True,
                "items": [
                    {
                        "title": _("Назначения на группы"),
                        "icon": "badge",
                        "link": reverse_lazy("admin:admin_panel_staffgroupassignment_changelist"),
                    },
                    {
                        "title": _("Лицевые счета менторов"),
                        "icon": "account_balance_wallet",
                        "link": reverse_lazy("admin:admin_panel_mentoraccount_changelist"),
                    },
                    {
                        "title": _("Транзакции GeekCoin"),
                        "icon": "currency_exchange",
                        "link": reverse_lazy("admin:admin_panel_geekcointransaction_changelist"),
                    },
                    {
                        "title": _("Регламент скидок"),
                        "icon": "percent",
                        "link": reverse_lazy("admin:admin_panel_discountregulation_changelist"),
                    },
                    {
                        "title": _("Расписание занятий"),
                        "icon": "calendar_month",
                        "link": reverse_lazy("admin:admin_panel_schedulesession_changelist"),
                    },
                    {
                        "title": _("Запросы помощи"),
                        "icon": "support_agent",
                        "link": reverse_lazy("admin:admin_panel_helprequest_changelist"),
                    },
                    {
                        "title": _("Документы студентов"),
                        "icon": "description",
                        "link": reverse_lazy("admin:admin_panel_studentdocument_changelist"),
                    },
                    {
                        "title": _("Обратная связь студентов"),
                        "icon": "feedback",
                        "link": reverse_lazy("admin:admin_panel_studentfeedback_changelist"),
                    },
                ],
            },
            {
                "title": _("Система и Настройки"),
                "separator": True,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Настройки платформы"),
                        "icon": "tune",
                        "link": reverse_lazy("admin:admin_panel_platformsetting_changelist"),
                    },
                    {
                        "title": _("Виньетки (Вход / Регистрация)"),
                        "icon": "portrait",
                        "link": reverse_lazy("admin:admin_panel_authvignetteitem_changelist"),
                    },
                    {
                        "title": _("Очередь Telegram"),
                        "icon": "send",
                        "link": reverse_lazy("admin:admin_panel_telegramoutbox_changelist"),
                    },
                ],
            },
        ],
    },
}


# --- API & REST FRAMEWORK CONFIGURATION ---
from datetime import timedelta

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'admin_panel.authentication.BcryptJWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_PARSER_CLASSES': (
        'admin_panel.api_utils.DualCaseJSONParser',
        'rest_framework.parsers.FormParser',
        'rest_framework.parsers.MultiPartParser',
    ),
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ),
    'DEFAULT_PAGINATION_CLASS': 'admin_panel.api_utils.BoundedPageNumberPagination',
    'PAGE_SIZE': 50,
}

SPECTACULAR_SETTINGS = {
    'ENUM_NAME_OVERRIDES': {
        'StatusEnum': 'admin_panel.models.SubmissionStatusChoices',
        'RoadmapNodeStateEnum': [('COMPLETED', 'COMPLETED'), ('ACTIVE', 'ACTIVE'), ('LOCKED', 'LOCKED')],
        'HackathonPhaseEnum': 'admin_panel.models.HackathonStatus',
        'ShopOrderStatusEnum': 'admin_panel.models.ShopOrderStatus',
        'ShopItemTypeEnum': 'admin_panel.models.ShopItemTypeChoices',
        'RoleChoicesEnum': 'admin_panel.models.RoleChoices',
        'AchievementCategoryEnum': 'admin_panel.models.AchievementCategoryChoices',
        'FeedbackCategoryEnum': 'admin_panel.models.FeedbackCategory',
        'FeedbackStatusEnum': 'admin_panel.models.FeedbackStatus',
        'HelpRequestStatusEnum': 'admin_panel.models.HelpRequestStatus',
        'ReferralStatusEnum': 'admin_panel.models.ReferralStatus',
        'AttendanceStatusEnum': 'admin_panel.models.AttendanceStatus',
        'ScheduleLessonTypeEnum': 'admin_panel.models.ScheduleLessonType',
        'StudentDocumentTypeEnum': 'admin_panel.models.StudentDocumentType',
        'GeekCoinTransactionTypeEnum': 'admin_panel.models.GeekCoinTransactionType',
    },
    'TITLE': 'MertsPlatform LMS API',
    'DESCRIPTION': 'Production REST API for MertsPlatform: Authentication, Curriculum, Homework Submissions, Media Assets & Dynamic Gamification Engine.',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'SWAGGER_UI_SETTINGS': {
        'deepLinking': True,
        'persistAuthorization': False,
        'displayOperationId': True,
    },
}

JWT_ACCESS_SECRET = os.getenv('JWT_ACCESS_SECRET', '').strip()

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=15),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=30),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': False,
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': JWT_ACCESS_SECRET or SECRET_KEY,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
}

CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_METHODS = [
    'DELETE',
    'GET',
    'OPTIONS',
    'PATCH',
    'POST',
    'PUT',
]
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    'idempotency-key',
]

DATA_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024


# Fail closed until the immutable owner IDs and Telegram webhook secret are configured.
PLATFORM_OWNER_USER_ID = os.getenv('PLATFORM_OWNER_USER_ID', '').strip()
_default_owner_admin_id = '1' if (DEBUG or TESTING) else ''
PLATFORM_OWNER_ADMIN_ID = os.getenv('PLATFORM_OWNER_ADMIN_ID', _default_owner_admin_id).strip()
TELEGRAM_WEBHOOK_SECRET = os.getenv('TELEGRAM_WEBHOOK_SECRET', '').strip()
LOGGING = {
    'version': 1, 'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {
        'telegram_service': {'handlers': ['console'], 'level': 'INFO', 'propagate': False},
        'security': {'handlers': ['console'], 'level': 'WARNING', 'propagate': False},
    },
}

TELEGRAM_MODE = os.getenv('TELEGRAM_MODE', 'polling').strip().lower()
if TELEGRAM_MODE not in ('polling', 'webhook', 'disabled'):
    TELEGRAM_MODE = 'polling'
TELEGRAM_OUTBOX_EAGER = (
    False if TESTING else os.getenv('TELEGRAM_OUTBOX_EAGER', 'False').strip().lower() in ('true', '1')
)
AUTH_RATE_LIMIT = int(os.getenv('AUTH_RATE_LIMIT', '10'))
AUTH_REFRESH_RATE_LIMIT = int(os.getenv('AUTH_REFRESH_RATE_LIMIT', '60'))
AI_ASSISTANT_RATE_LIMIT = int(os.getenv('AI_ASSISTANT_RATE_LIMIT', '10'))
AI_ASSISTANT_IP_RATE_LIMIT = int(os.getenv('AI_ASSISTANT_IP_RATE_LIMIT', '20'))
AI_ASSISTANT_DAILY_LIMIT = int(os.getenv('AI_ASSISTANT_DAILY_LIMIT', '30'))
AI_TUTOR_RATE_LIMIT = int(os.getenv('AI_TUTOR_RATE_LIMIT', '25'))
_default_proxy_hops = '0' if TESTING else ('1' if os.getenv('TRUST_HTTPS_PROXY', '1') == '1' else '0')
AUTH_TRUSTED_PROXY_HOPS = max(0, int(os.getenv('AUTH_TRUSTED_PROXY_HOPS', _default_proxy_hops)))
