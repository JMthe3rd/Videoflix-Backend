"""Exercise real RQ enqueue/dequeue behavior with an isolated Redis
emulator.
"""

from unittest.mock import patch

import fakeredis
from django.test import SimpleTestCase
from rq import Queue, SimpleWorker

from auth_app.tasks import enqueue_account_email
from videos_app.tasks import enqueue_cleanup, enqueue_video


class QueueTests(SimpleTestCase):
    """Validate task serialization and configured retry/deadline policies."""

    def setUp(self):
        """Connect a real RQ queue to a private in-memory Redis instance."""
        self.queue = Queue("default", connection=fakeredis.FakeRedis())

    def test_email_job_serialization_and_worker_execution(self):
        """Round-trip an email job through RQ's actual worker."""
        with patch(
            "auth_app.tasks.django_rq.get_queue", return_value=self.queue
        ):
            job = enqueue_account_email(42, "activate")
        self.assertEqual(job.args, (42, "activate"))
        self.assertEqual(job.retries_left, 3)
        with patch("auth_app.tasks.send_account_email") as send:
            self.run_worker()
        send.assert_called_once_with(42, "activate")
        self.assertEqual(job.get_status().value, "finished")

    def run_worker(self):
        """Process queued work synchronously for portable tests."""
        worker = SimpleWorker([self.queue], connection=self.queue.connection)
        worker.work(burst=True, logging_level="ERROR")

    def test_video_job_has_extended_deadline(self):
        """Keep conversions from inheriting the short email timeout."""
        with patch(
            "videos_app.tasks.django_rq.get_queue", return_value=self.queue
        ):
            job = enqueue_video(17)
        self.assertEqual(job.args, (17,))
        self.assertEqual(job.timeout, 3600)
        self.assertEqual(job.retries_left, 1)

    def test_cleanup_job_arguments(self):
        """Preserve safe storage names through the serialized cleanup job."""
        with patch(
            "videos_app.tasks.django_rq.get_queue", return_value=self.queue
        ):
            job = enqueue_cleanup(
                "videos/uuid/source.mp4", "thumbnails/uuid.jpg"
            )
        self.assertEqual(
            job.args, ("videos/uuid/source.mp4", "thumbnails/uuid.jpg")
        )
