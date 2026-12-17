"""Exercise real FFmpeg conversion and subsequent authenticated HLS
delivery.
"""

import shutil
import subprocess
from pathlib import Path
from unittest import skipUnless

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from videos_app.encoding import create_rendition
from videos_app.models import Video
from videos_app.tasks import process_video

from .base import BackendTestCase

SOURCE_COMMAND = [
    "ffmpeg",
    "-v",
    "error",
    "-y",
    "-f",
    "lavfi",
    "-i",
    "testsrc2=size=320x180:rate=12",
    "-f",
    "lavfi",
    "-i",
    "sine=frequency=440:sample_rate=44100",
    "-t",
    "0.6",
    "-c:v",
    "libx264",
    "-preset",
    "ultrafast",
    "-c:a",
    "aac",
]


PROBE_COMMAND = [
    "ffprobe",
    "-v",
    "error",
    "-select_streams",
    "v:0",
    "-show_entries",
    "stream=height",
    "-of",
    "csv=p=0",
]
RESOLUTIONS = [("480p", 480), ("720p", 720), ("1080p", 1080)]


SILENT_COMMAND = [
    "ffmpeg",
    "-v",
    "error",
    "-y",
    "-f",
    "lavfi",
    "-i",
    "testsrc2=size=160x90:rate=12",
    "-t",
    "0.2",
    "-an",
    "-c:v",
    "libx264",
    "-preset",
    "ultrafast",
]


@skipUnless(
    shutil.which("ffmpeg"), "FFmpeg is required for encoding integration"
)
@override_settings(FFMPEG_PRESET="ultrafast")
class EncodingIntegrationTests(BackendTestCase):
    """Convert a synthetic clip with all three production resolutions."""

    def create_source(self):
        """Generate a small synthetic audio/video clip."""
        source = self.root / "fixture.mp4"
        subprocess.run(
            [*SOURCE_COMMAND, str(source)],
            check=True,
            capture_output=True,
            timeout=30,
        )
        return source

    def test_real_encoding_generates_playable_private_renditions(self):
        """Publish complete HLS output, a thumbnail and ready metadata."""
        video = self.create_synthetic_video()
        process_video(video.pk)
        video.refresh_from_db()
        self.assertEqual(video.status, Video.Status.READY)
        self.assertTrue(Path(video.thumbnail.path).is_file())
        self.login()
        self.check_renditions(video)
        self.assertEqual(
            self.client.get("/api/video/").data[0]["id"], video.pk
        )

    def create_synthetic_video(self):
        """Save the generated fixture through the actual private storage."""
        source = self.create_source()
        return Video.objects.create(
            title="Synthetic test",
            description="Generated fixture",
            category="Test",
            video_file=SimpleUploadedFile("fixture.mp4", source.read_bytes()),
        )

    def check_renditions(self, video):
        """Probe codec dimensions and consume protected HLS responses."""
        directory = Path(video.video_file.path).parent / "hls"
        for resolution, height in RESOLUTIONS:
            self.check_height(directory / resolution / "index.m3u8", height)
            response = self.client.get(
                f"/api/video/{video.pk}/{resolution}/index.m3u8"
            )
            self.assertIn(
                b"#EXT-X-ENDLIST", b"".join(response.streaming_content)
            )

    def check_height(self, playlist, height):
        """Ask FFprobe for the actual encoded frame height."""
        result = subprocess.run(
            [*PROBE_COMMAND, str(playlist)],
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertIn(str(height), result.stdout)

    def test_silent_video_can_be_encoded(self):
        """Accept silent sources through the optional audio map."""
        source = self.root / "silent.mp4"
        subprocess.run(
            [*SILENT_COMMAND, str(source)],
            check=True,
            capture_output=True,
            timeout=30,
        )
        create_rendition(source, self.root / "output", "480p", 480)
        playlist = self.root / "output" / "480p" / "index.m3u8"
        self.assertTrue(playlist.is_file())
        self.check_height(playlist, 480)
