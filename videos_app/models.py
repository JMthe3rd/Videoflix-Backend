"""Store video metadata and asynchronous processing state."""

from django.core.validators import FileExtensionValidator
from django.db import models

from .storage import PrivateVideoStorage, original_upload_path


class Video(models.Model):
    """Publish videos only after every required HLS rendition is ready."""

    class Status(models.TextChoices):
        """Expose processing outcomes to administrators."""

        PROCESSING = "processing", "Processing"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    title = models.CharField(max_length=255)
    description = models.TextField()
    category = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    video_file = models.FileField(
        upload_to=original_upload_path,
        storage=PrivateVideoStorage(),
        validators=[
            FileExtensionValidator(["mp4", "mov", "mkv", "webm", "avi"])
        ],
    )
    thumbnail = models.FileField(blank=True, editable=False)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PROCESSING,
    )
    processing_error = models.TextField(blank=True, editable=False)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        """Identify a video by its title in admin lists."""
        return self.title
