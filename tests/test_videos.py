"""Verify private streaming, metadata caching and video lifecycle hooks."""

from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from videos_app.cache import invalidate_catalog
from videos_app.models import Video
from videos_app.tasks import cleanup_video_files, process_video

from .base import BackendTestCase

METADATA_FIELDS = {
    "id",
    "created_at",
    "title",
    "description",
    "thumbnail_url",
    "category",
}


class CatalogTests(BackendTestCase):
    """Verify metadata shape, order and authentication before cache access."""

    def test_only_ready_videos_are_returned_newest_first(self):
        """Match the flat newest-first JSON array consumed by the frontend."""
        self.login()
        first = self.video(title="First")
        second = self.video(title="Second")
        self.video(ready=False)
        response = self.client.get("/api/video/")
        self.assert_status(response)
        self.assertEqual(
            [v["id"] for v in response.data], [second.pk, first.pk]
        )
        self.check_metadata_shape(response.data[0])

    def check_metadata_shape(self, metadata):
        """Expose only documented metadata and a public thumbnail URL."""
        self.assertEqual(set(metadata), METADATA_FIELDS)
        self.assertTrue(
            metadata["thumbnail_url"].startswith("http://testserver/media/")
        )
        self.assertNotIn("video_file", metadata)

    def test_cache_hit_skips_catalog_query_but_not_authentication(self):
        """Do not let cached responses leak to unauthenticated callers."""
        self.login()
        self.video()
        self.client.get("/api/video/")
        with patch("videos_app.api.views.Video.objects.filter") as query:
            self.assert_status(self.client.get("/api/video/"), 200)
            query.assert_not_called()
        anonymous = APIClient()
        self.assert_status(anonymous.get("/api/video/"), 401)

    def test_metadata_edits_and_deletes_invalidate_cached_catalog(self):
        """Publish committed catalog changes across worker processes."""
        self.login()
        video = self.video()
        self.client.get("/api/video/")
        with self.captureOnCommitCallbacks(execute=True):
            video.title = "Updated title"
            video.save()
        metadata = self.client.get("/api/video/").data[0]
        self.assertEqual(metadata["title"], "Updated title")
        self.check_catalog_deletion(video)

    def check_catalog_deletion(self, video):
        """Remove deleted catalog entries and queue their file cleanup."""
        with self.captureOnCommitCallbacks(execute=True):
            video.delete()
        self.assertEqual(self.client.get("/api/video/").data, [])
        self.cleanup_queue.assert_called_once()

    def test_new_video_conversion_is_queued_after_commit_only(self):
        """Skip conversion when metadata of an existing video changes."""
        with self.captureOnCommitCallbacks(execute=True):
            video = self.video(ready=False)
        self.video_queue.assert_called_once_with(video.pk)
        with self.captureOnCommitCallbacks(execute=True):
            video.title = "Metadata edit"
            video.save()
        self.video_queue.assert_called_once()

    def test_failed_videos_are_not_visible(self):
        """Exclude failed conversions even if partial output files exist."""
        self.login()
        video = self.video()
        Video.objects.filter(pk=video.pk).update(status=Video.Status.FAILED)
        invalidate_catalog()
        self.assertEqual(self.client.get("/api/video/").data, [])
        self.assert_status(
            self.client.get(f"/api/video/{video.pk}/480p/index.m3u8"), 404
        )


class StreamingTests(BackendTestCase):
    """Restrict file delivery to authenticated safe catalog paths."""

    def test_playlist_and_segment_types_for_all_resolutions(self):
        """Return authenticated playlists and TS bytes for every rendition."""
        self.login()
        video = self.video()
        for resolution in ["480p", "720p", "1080p"]:
            self.check_stream_types(f"/api/video/{video.pk}/{resolution}/")

    def check_stream_types(self, prefix):
        """Check both documented MIME types and streamed file contents."""
        playlist = self.client.get(prefix + "index.m3u8")
        self.assertEqual(
            playlist["Content-Type"], "application/vnd.apple.mpegurl"
        )
        self.assertIn(b"000.ts", b"".join(playlist.streaming_content))
        segment = self.client.get(prefix + "000.ts")
        self.assertEqual(segment["Content-Type"], "video/MP2T")
        self.assertEqual(
            b"".join(segment.streaming_content), b"transport-stream-data"
        )

    def test_every_stream_request_requires_authentication(self):
        """Protect segments as well as playlists and catalog metadata."""
        video = self.video()
        for suffix in ["index.m3u8", "000.ts"]:
            response = self.client.get(f"/api/video/{video.pk}/480p/{suffix}")
            self.assert_status(response, 401)

    def test_missing_unsafe_and_unready_files_are_not_served(self):
        """Reject traversal, unsafe filenames and unsupported resolutions."""
        self.login()
        video = self.video()
        prefix = f"/api/video/{video.pk}/"
        self.check_invalid_stream_paths(prefix)
        Video.objects.filter(pk=video.pk).update(
            status=Video.Status.PROCESSING
        )
        self.assert_status(self.client.get(prefix + "480p/index.m3u8"), 404)

    def check_invalid_stream_paths(self, prefix):
        """Exercise missing segments and path traversal attempts."""
        paths = [
            "2160p/index.m3u8",
            "480p/missing.ts",
            "480p/source.mp4",
            "480p/001.ts",
            "480p/..%2Fsource.mp4",
        ]
        for suffix in paths:
            self.assert_status(self.client.get(prefix + suffix), 404)

    def test_originals_and_hls_are_outside_public_media(self):
        """The unchanged Nginx /media alias must expose neither source nor
        HLS.
        """
        video = self.video()
        source = Path(video.video_file.path)
        self.assertFalse(source.is_relative_to(self.root / "public"))
        with self.assertRaises(ValueError):
            _ = video.video_file.url
        self.assert_status(
            self.client.get("/media/" + video.video_file.name), 404
        )

    def test_signed_out_users_cannot_reuse_stream_cookies(self):
        """Re-check the login session on every segment request."""
        self.login()
        video = self.video()
        copied = APIClient()
        copied.cookies = self.client.cookies.copy()
        self.post("/api/logout/", {})
        self.assert_status(
            copied.get(f"/api/video/{video.pk}/480p/000.ts"), 401
        )


class ProcessingTests(BackendTestCase):
    """Verify background task outcomes without invoking real FFmpeg here."""

    def test_processing_failure_is_visible_to_admin(self):
        """Keep failed videos private and re-raise errors for RQ retry
        handling.
        """
        video = self.video(ready=False)
        with patch(
            "videos_app.tasks.create_rendition",
            side_effect=RuntimeError("bad input"),
        ):
            with self.assertRaises(RuntimeError):
                process_video(video.pk)
        video.refresh_from_db()
        self.assertEqual(video.status, Video.Status.FAILED)
        self.assertIn("RQ job logs", video.processing_error)

    def test_deleted_video_jobs_are_no_ops(self):
        """Queued work must tolerate videos removed before the worker
        starts.
        """
        with patch("videos_app.tasks.create_rendition") as convert:
            process_video(9999)
        convert.assert_not_called()

    def test_cleanup_removes_only_the_associated_files(self):
        """Delete private source/output and its generated public thumbnail."""
        video = self.video()
        directory = Path(video.video_file.path).parent
        thumbnail = self.root / "public" / "thumbnails" / "test.jpg"
        thumbnail.parent.mkdir(parents=True)
        thumbnail.write_bytes(b"thumbnail")
        cleanup_video_files(video.video_file.name, "thumbnails/test.jpg")
        self.assertFalse(directory.exists())
        self.assertFalse(thumbnail.exists())

    def test_cleanup_rejects_paths_outside_expected_directories(self):
        """Never recursively remove arbitrary directories passed to a job."""
        marker = self.root / "public" / "keep.txt"
        marker.parent.mkdir(parents=True)
        marker.write_text("keep")
        cleanup_video_files("videos/source.mp4", "keep.txt")
        self.assertTrue(marker.exists())

    def test_admin_can_render_immutable_private_source(self):
        """Avoid generating a public FileField URL on an existing admin
        form.
        """
        user = self.account()
        user.is_staff = user.is_superuser = True
        user.save()
        self.client.force_login(user)
        video = self.video()
        response = self.client.get(
            f"/admin/videos_app/video/{video.pk}/change/"
        )
        self.assert_status(response, 200)
        self.assertContains(response, video.video_file.name)

    def test_admin_rejects_non_video_extensions(self):
        """Apply model validators when admins submit a new upload."""
        from django.forms import modelform_factory

        form_class = modelform_factory(
            Video, fields=["title", "description", "category", "video_file"]
        )
        form = form_class(
            data={"title": "Bad", "description": "Bad", "category": "Drama"},
            files={"video_file": SimpleUploadedFile("unsafe.html", b"bad")},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("video_file", form.errors)


class AdminRecoveryTests(BackendTestCase):
    """Verify that staff recovery actions queue work without duplicates."""

    def test_retry_claims_failed_videos_once(self):
        """Ignore ready videos and avoid resubmitting an active retry."""
        from django.contrib import admin

        video = self.video()
        Video.objects.filter(pk=video.pk).update(status=Video.Status.FAILED)
        handler = admin.site._registry[Video]
        with patch("videos_app.admin.enqueue_video") as enqueue:
            with patch.object(handler, "message_user"):
                handler.retry_processing(None, Video.objects.all())
                handler.retry_processing(None, Video.objects.all())
        enqueue.assert_called_once_with(video.pk)
        video.refresh_from_db()
        self.assertEqual(video.status, Video.Status.PROCESSING)

    def test_resend_activation_ignores_active_accounts(self):
        """Resend activation mail only to inactive accounts."""
        from django.contrib import admin

        from auth_app.models import User

        user = self.account(active=False)
        self.account(email="active@example.com")
        handler = admin.site._registry[User]
        with patch("auth_app.admin.enqueue_account_email") as enqueue:
            with patch.object(handler, "message_user"):
                handler.resend_activation(None, User.objects.all())
        enqueue.assert_called_once_with(user.pk, "activate")
