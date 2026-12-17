"""Register the account app and its signal handlers."""

from django.apps import AppConfig


class AuthAppConfig(AppConfig):
    """Load account lifecycle hooks once during Django startup."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "auth_app"

    def ready(self):
        """Import signal receivers after the model registry is ready."""
        from . import signals  # noqa: F401
