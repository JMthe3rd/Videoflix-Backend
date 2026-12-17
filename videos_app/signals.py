"""Queue video work and invalidate metadata after database commits."""

from functools import partial

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .cache import invalidate_catalog
from .models import Video
from .tasks import enqueue_cleanup, enqueue_video


@receiver(post_save, sender=Video)
def video_saved(sender, instance, created, raw=False, **kwargs):
    """Start conversion only for new videos, never for metadata edits."""
    if raw:
        return
    transaction.on_commit(invalidate_catalog)
    if created:
        transaction.on_commit(partial(enqueue_video, instance.pk))


@receiver(post_delete, sender=Video)
def video_deleted(sender, instance, **kwargs):
    """Remove private and public artifacts only after deletion is committed."""
    transaction.on_commit(invalidate_catalog)
    transaction.on_commit(
        partial(
            enqueue_cleanup,
            instance.video_file.name,
            instance.thumbnail.name,
        )
    )
