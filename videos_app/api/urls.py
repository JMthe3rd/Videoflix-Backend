"""Match the frontend's catalog and HLS request paths."""

from django.urls import path

from .views import VideoListView, VideoPlaylistView, VideoSegmentView

urlpatterns = [
    path("video/", VideoListView.as_view()),
    path(
        "video/<int:movie_id>/<str:resolution>/index.m3u8",
        VideoPlaylistView.as_view(),
    ),
    path(
        "video/<int:movie_id>/<str:resolution>/<str:segment>",
        VideoSegmentView.as_view(),
    ),
]
