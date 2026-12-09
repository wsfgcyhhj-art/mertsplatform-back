from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class AdminPanelConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'admin_panel'
    verbose_name = _('MertsPlatform — Управление платформой')

    def ready(self):
        import admin_panel.signals  # noqa
        import admin_panel.extensions  # noqa
