"""Upload videos, edit metadata and retry failed conversions."""

from django.contrib import admin, messages

from .models import Video
from .tasks import enqueue_video


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    """Keep original sources immutable to avoid races with background jobs."""

    list_display = ["title", "category", "status", "created_at"]
    list_filter = ["status", "category"]
    search_fields = ["title", "description"]
    readonly_fields = ["created_at", "status", "processing_error"]
    actions = ["retry_processing"]

    def get_fields(self, request, obj=None):
        """Show an upload field only when creating a new video."""
        source = "source_name" if obj else "video_file"
        return [
            "title",
            "description",
            "category",
            source,
            "created_at",
            "status",
            "processing_error",
        ]

    def get_readonly_fields(self, request, obj=None):
        """Display an original filename without generating a public link."""
        return (
            [*self.readonly_fields, "source_name"]
            if obj
            else self.readonly_fields
        )

    @admin.display(description="Original video")
    def source_name(self, obj):
        """Expose the storage name only inside the staff-only admin."""
        return obj.video_file.name

    @admin.action(description="Retry processing failed videos")
    def retry_processing(self, request, queryset):
        """Use a conditional update to prevent concurrent retry submissions."""
        for video in queryset.filter(status=Video.Status.FAILED):
            claimed = Video.objects.filter(
                pk=video.pk, status=Video.Status.FAILED
            ).update(
                status=Video.Status.PROCESSING,
                processing_error="",
            )
            if claimed:
                enqueue_video(video.pk)
        self.message_user(
            request, "Failed videos queued for processing.", messages.SUCCESS
        )
