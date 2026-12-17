"""Keep source videos and streams out of Nginx's public media directory."""

import re
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateVideoStorage(FileSystemStorage):
    """Resolve private storage dynamically, including isolated test roots."""

    @property
    def base_location(self):
        """Use a directory not exposed by the supplied Nginx config."""
        return str(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self):
        """Return the absolute private root without caching settings."""
        return str(Path(self.base_location).resolve())

    def url(self, name):
        """Never advertise a public URL for a private original video."""
        raise ValueError("Private videos are only available through the API.")


def original_upload_path(instance, filename):
    """Use an independent UUID directory rather than user-supplied paths."""
    suffix = Path(filename).suffix.lower()
    suffix = suffix if re.fullmatch(r"\.[a-z0-9]{1,10}", suffix) else ".video"
    return f"videos/{uuid4().hex}/source{suffix}"


def video_directory(video):
    """Resolve this video's private directory from its stored source path."""
    return Path(video.video_file.path).parent
