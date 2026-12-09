from django.conf import settings
from django.middleware.locale import LocaleMiddleware
from django.utils import translation


class AdminDefaultRuLocaleMiddleware(LocaleMiddleware):
    """Activate language from cookie only; default to LANGUAGE_CODE instead of browser Accept-Language."""

    def process_request(self, request):
        supported = {code.lower() for code, _label in getattr(settings, 'LANGUAGES', ())}
        cookie_lang = (request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME) or '').strip().lower()
        language = cookie_lang if cookie_lang in supported else settings.LANGUAGE_CODE
        translation.activate(language)
        request.LANGUAGE_CODE = translation.get_language()
