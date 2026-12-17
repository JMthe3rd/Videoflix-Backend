"""Process videos in RQ and publish only complete renditions."""

import logging
import shutil
import tempfile
from pathlib import Path

import django_rq
from django.conf import settings
from rq import Retry

from .cache import invalidate_catalog
from .encoding import create_rendition, create_thumbnail
from .models import Video
from .storage import PrivateVideoStorage, video_directory

logger = logging.getLogger(__name__)


def enqueue_video(video_id):
    """Use a longer job deadline than the default email queue timeout."""
    return django_rq.get_queue("default").enqueue(
        process_video,
        video_id,
        job_timeout=settings.VIDEO_TASK_TIMEOUT,
        retry=Retry(max=1),
    )


def enqueue_cleanup(source_name, thumbnail_name):
    """Defer file deletion so large video directories never block requests."""
    return django_rq.get_queue("default").enqueue(
        cleanup_video_files,
        source_name,
        thumbnail_name,
        retry=Retry(max=3),
    )


def update_video(video_id, **values):
    """Update processing state and invalidate the shared catalog cache."""
    changed = Video.objects.filter(pk=video_id).update(**values)
    invalidate_catalog()
    return changed


def process_video(video_id):
    """Record failures for admin recovery and let RQ handle retries."""
    video = Video.objects.filter(pk=video_id).first()
    if video is None:
        return
    update_video(video_id, status=Video.Status.PROCESSING, processing_error="")
    try:
        with tempfile.TemporaryDirectory(prefix="videoflix-") as temporary:
            build_video(video, Path(temporary))
    except Exception:
        record_failure(video_id)
        raise


def build_video(video, temporary):
    """Generate every required asset before exposing a video in the catalog."""
    source = video.video_file.path
    for resolution, height in settings.VIDEO_RESOLUTIONS.items():
        create_rendition(source, temporary, resolution, height)
    create_thumbnail(source, temporary / "thumbnail.jpg")
    if not Video.objects.filter(pk=video.pk).exists():
        return
    publish_video(video, temporary)


def publish_video(video, temporary):
    """Install complete output and mark the video ready as the final step."""
    target = video_directory(video) / "hls"
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(temporary, target, ignore=shutil.ignore_patterns("*.jpg"))
    thumbnail_name = publish_thumbnail(video, temporary)
    published = update_video(
        video.pk,
        status=Video.Status.READY,
        thumbnail=thumbnail_name,
        processing_error="",
    )
    if not published:
        cleanup_video_files(video.video_file.name, thumbnail_name)


def publish_thumbnail(video, temporary):
    """Copy the generated thumbnail into the public media volume."""
    name = f"thumbnails/{video_directory(video).name}.jpg"
    thumbnail = Path(settings.MEDIA_ROOT) / name
    thumbnail.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(temporary / "thumbnail.jpg", thumbnail)
    return name


def record_failure(video_id):
    """Store a safe admin message and log the actual processing exception."""
    update_video(
        video_id,
        status=Video.Status.FAILED,
        processing_error="Video processing failed. See RQ job logs.",
    )
    logger.exception("Video %s processing failed", video_id)


def cleanup_video_files(source_name, thumbnail_name):
    """Restrict cleanup to generated video folders and public thumbnails."""
    storage = PrivateVideoStorage()
    source = Path(storage.path(source_name))
    private_root = Path(storage.location) / "videos"
    if source.parent.parent == private_root and source.name.startswith(
        "source."
    ):
        shutil.rmtree(source.parent, ignore_errors=True)
    thumbnail = (Path(settings.MEDIA_ROOT) / thumbnail_name).resolve()
    allowed = (Path(settings.MEDIA_ROOT) / "thumbnails").resolve()
    if thumbnail_name and thumbnail.parent == allowed:
        thumbnail.unlink(missing_ok=True)
