"""Serialize the exact metadata shape consumed by the course frontend."""

from rest_framework import serializers

from videos_app.models import Video


class VideoSerializer(serializers.ModelSerializer):
    """Keep source paths and processing internals out of the public catalog."""

    thumbnail_url = serializers.SerializerMethodField()

    class Meta:
        model = Video
        fields = [
            "id",
            "created_at",
            "title",
            "description",
            "thumbnail_url",
            "category",
        ]

    def get_thumbnail_url(self, video):
        """Build absolute thumbnail links from a public relative media URL."""
        request = self.context["request"]
        return request.build_absolute_uri(video.thumbnail.url)
