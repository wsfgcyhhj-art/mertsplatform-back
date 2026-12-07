import json
import logging

from django.conf import settings
from django.contrib.auth.signals import user_login_failed
from django.dispatch import receiver

from .throttles import client_ip


logger = logging.getLogger('security')


def log_security_event(request, event, status, *, login=None):
    user = getattr(request, 'user', None)
    logger.warning(json.dumps({
        'event': event,
        'status': status,
        'ip': client_ip(request),
        'path': request.path[:512],
        'user_agent': request.headers.get('User-Agent', '')[:256],
        'user_id': str(user.pk) if getattr(user, 'is_authenticated', False) else None,
        'login': login.strip().lower()[:255] if isinstance(login, str) else None,
    }))


@receiver(user_login_failed)
def mark_admin_login_failure(sender, request, credentials, **kwargs):
    admin_login_path = f"/{settings.ADMIN_URL_PATH.strip('/')}/login/"
    if request is not None and request.method == 'POST' and request.path == admin_login_path:
        request.security_admin_login_failed = credentials.get('username', '')


class SecurityLoggingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        admin_login = getattr(request, 'security_admin_login_failed', None)
        if admin_login is not None:
            log_security_event(request, 'admin_login_failed', response.status_code, login=admin_login)
            response['X-Merts-Admin-Login-Failed'] = '1'
        elif response.status_code == 429:
            log_security_event(request, 'rate_limited', 429)
        elif response.status_code == 403 and request.path.startswith('/api/v1/'):
            log_security_event(request, 'access_denied', 403)
        return response
