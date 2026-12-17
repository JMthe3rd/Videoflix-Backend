"""Resolve protected stream paths without exposing arbitrary files."""

import re

from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound

from videos_app.models import Video
from videos_app.storage import video_directory


def stream_file(movie_id, resolution, filename):
    """Restrict playlist and segment requests to ready, known resolutions."""
    if resolution not in settings.VIDEO_RESOLUTIONS:
        raise NotFound()
    if filename != "index.m3u8" and not re.fullmatch(r"[0-9]+\.ts", filename):
        raise NotFound()
    video = get_object_or_404(Video, pk=movie_id, status=Video.Status.READY)
    directory = (video_directory(video) / "hls" / resolution).resolve()
    path = (directory / filename).resolve()
    if path.parent != directory or not path.is_file():
        raise NotFound()
    return path
