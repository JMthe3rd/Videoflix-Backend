"""Register video lifecycle receivers."""

from django.apps import AppConfig


class VideosAppConfig(AppConfig):
    """Initialize asynchronous processing and cache invalidation hooks."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "videos_app"

    def ready(self):
        """Connect receivers after all models have been loaded."""
        from . import signals  # noqa: F401
