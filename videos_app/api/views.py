"""Serve authenticated catalog metadata and private HLS files."""

from django.core.cache import cache
from django.http import FileResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from videos_app.cache import catalog_cache_key
from videos_app.models import Video

from .serializers import VideoSerializer
from .utils import stream_file


class VideoListView(APIView):
    """Cache ready metadata while authenticating every requesting account."""

    def get(self, request):
        """Return a flat newest-first list without pagination."""
        key = catalog_cache_key()
        videos = cache.get(key)
        if videos is None:
            queryset = Video.objects.filter(status=Video.Status.READY)
            videos = VideoSerializer(
                queryset, many=True, context={"request": request}
            ).data
            cache.set(key, videos, timeout=300)
        response = Response(videos)
        response["Cache-Control"] = "private, no-store"
        return response


class VideoPlaylistView(APIView):
    """Require cookie authentication before reading a rendition playlist."""

    def get(self, request, movie_id, resolution):
        """Return the playlist with its relative authenticated segment URLs."""
        path = stream_file(movie_id, resolution, "index.m3u8")
        response = FileResponse(
            path.open("rb"), content_type="application/vnd.apple.mpegurl"
        )
        response["Cache-Control"] = "private, no-store"
        return response


class VideoSegmentView(APIView):
    """Serve individual TS segments only through the protected API."""

    def get(self, request, movie_id, resolution, segment):
        """Stream a bounded known file without loading it into memory."""
        path = stream_file(movie_id, resolution, segment)
        response = FileResponse(path.open("rb"), content_type="video/MP2T")
        response["Cache-Control"] = "private, no-store"
        return response
