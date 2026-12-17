"""Share isolated file roots and account fixtures across backend tests."""

import tempfile
from pathlib import Path
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from auth_app.models import User
from videos_app.models import Video

PASSWORD = "A-strong-example-password-391!"


class BackendTestCase(TestCase):
    """Never touch real videos, email providers or Redis from unit tests."""

    def setUp(self):
        """Configure temporary storage and suppress external queue
        connections.
        """
        self.client = APIClient()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.configure_storage()
        self.configure_queues()
        cache.clear()

    def configure_queues(self):
        """Isolate all post-commit job scheduling from Redis."""
        self.mail_queue = self.mock_queue(
            "auth_app.signals.enqueue_account_email"
        )
        self.video_queue = self.mock_queue("videos_app.signals.enqueue_video")
        self.cleanup_queue = self.mock_queue(
            "videos_app.signals.enqueue_cleanup"
        )

    def configure_storage(self):
        """Place both private originals and public thumbnails in a temp dir."""
        config = override_settings(
            MEDIA_ROOT=self.root / "public",
            PRIVATE_MEDIA_ROOT=self.root / "private",
        )
        config.enable()
        self.addCleanup(config.disable)

    def mock_queue(self, target):
        """Patch a queue boundary and restore it automatically."""
        mock = patch(target)
        self.addCleanup(mock.stop)
        return mock.start()

    def account(self, active=True, email="viewer@example.com"):
        """Create a hashed account without triggering registration mail."""
        return User.objects.create_user(
            username=email,
            email=email,
            password=PASSWORD,
            is_active=active,
        )

    def login(self, user=None):
        """Authenticate through the actual API so tests use real JWT
        cookies.
        """
        user = user or self.account()
        return self.client.post(
            "/api/login/",
            {
                "email": user.email,
                "password": PASSWORD,
            },
            format="json",
        )

    def video(self, ready=True, title="Example video"):
        """Create a metadata fixture and a tiny private HLS playlist."""
        video = Video.objects.create(
            title=title,
            description="A test video",
            category="Drama",
            video_file=SimpleUploadedFile("clip.mp4", b"fixture-original"),
            thumbnail="thumbnails/test.jpg",
            status=Video.Status.READY if ready else Video.Status.PROCESSING,
        )
        self.write_stream(video)
        return video

    def write_stream(self, video):
        """Write minimal test files for all documented resolutions."""
        for resolution in ["480p", "720p", "1080p"]:
            folder = Path(video.video_file.path).parent / "hls" / resolution
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "index.m3u8").write_text("#EXTM3U\n000.ts\n")
            (folder / "000.ts").write_bytes(b"transport-stream-data")

    def post(self, path, data=None, **headers):
        """Send the JSON payload expected by every account endpoint."""
        return self.client.post(path, data or {}, format="json", **headers)

    def assert_status(self, response, expected=200):
        """Report response data alongside an unexpected HTTP status."""
        self.assertEqual(
            response.status_code, expected, getattr(response, "data", None)
        )
