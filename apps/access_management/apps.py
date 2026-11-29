from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _auto_seed_permissions(sender, **kwargs):
    try:
        from apps.access_management.default_permissions import seed_default_permissions
        seed_default_permissions()
    except Exception:
        pass


class AccessManagementConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.access_management'
    verbose_name = 'Access Management & Permissions'

    def ready(self):
        from project.media_cleanup import register_media_cleanup_signals

        register_media_cleanup_signals()
        post_migrate.connect(_auto_seed_permissions, sender=self)
