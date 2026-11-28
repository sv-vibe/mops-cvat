# SPDX-License-Identifier: MIT

from unittest.mock import Mock, patch
from uuid import uuid4

from django.test import TestCase
from requests import ConnectionError

from cvat.apps.dataset_manager import lakefs_publish as publisher
from cvat.apps.engine.models import Data, LakeFSDataset, LakeFSPublication


class PublicationRecoveryTest(TestCase):
    def setUp(self):
        self.destination = LakeFSDataset.objects.create(
            key="destination", identity=["origin", "repo", "main", ""]
        )
        self.op = LakeFSPublication.objects.create(
            id=uuid4(),
            destination=self.destination,
            request={"storage": 1, "target": "project", "target_id": 72},
        )
        self.client_factory = self.enterContext(patch.object(publisher, "client_for"))
        self.api = self.client_factory.return_value.api
        self.api.head.return_value = "base"
        self.snapshot = {"state": {"classes": ["car"]}, "selected": [2], "skipped": [1, 3]}
        self.enterContext(patch.object(publisher.RepositoryTree, "inventory", return_value={}))
        self.capture = self.enterContext(
            patch.object(publisher, "capture", return_value=self.snapshot)
        )

    def test_capture_survives_crash_before_first_write(self):
        self.api.request.side_effect = ConnectionError("worker interrupted")
        with self.assertRaises(ConnectionError):
            publisher.publish(self.op.pk)
        self.op.refresh_from_db()
        self.assertEqual(self.op.snapshot, self.snapshot)
        self.assertIsNone(self.op.result)
        self.destination.refresh_from_db()
        self.assertEqual(self.destination.state, {})

        self.api.request.side_effect = None
        self.api.request.return_value.json.return_value = {"results": []}
        with patch.object(publisher.RepositoryTree, "changes", return_value=({}, set(), {})):
            result = publisher.publish(self.op.pk)
        self.assertEqual(
            result, {"commit_id": "base", "outcome": "unchanged", "skipped_task_ids": [1, 3]}
        )
        self.capture.assert_called_once()
        self.destination.refresh_from_db()
        self.assertEqual(self.destination.state, self.snapshot["state"])

    def test_recover_lost_merge_below_external_commit(self):
        op, branch = publisher.prepare(self.op)
        self.api.head.return_value = "external"
        history = {
            "commits/external": {
                "metadata": {
                    publisher.OPERATION_KEY: str(op.pk),
                    "cvat_expected_base": "published",
                    "cvat-confirmation": op.snapshot["confirmation"],
                },
                "parents": ["published"],
            },
            "commits/published": {
                "metadata": {
                    publisher.OPERATION_KEY: str(op.pk),
                    "cvat_expected_base": "base",
                    "cvat-confirmation": op.snapshot["confirmation"],
                },
                "parents": ["base"],
            },
        }

        def request(method, path, **kwargs):
            if method == "GET":
                return Mock(json=lambda: history[path])
            self.assertEqual(method, "DELETE")
            self.assertIn(path.removeprefix("branches/"), op.branches)

        self.api.request.side_effect = request
        publisher.apply_and_confirm(op, branch)
        self.op.refresh_from_db()
        self.assertEqual(self.op.result["commit_id"], "published")
        publisher.cleanup_confirmed(self.op, self.op)
        self.api.reset_mock()
        self.assertEqual(publisher.publish(self.op.pk), self.op.result)
        self.api.head.assert_not_called()
        self.capture.assert_called_once()

    def test_legacy_deletion_restore_and_redelete(self):
        data = Data(deleted_frames=[3])
        data.record_frame_deletions([3])
        self.assertEqual(data.deletion_generations, {"3": 1})
        data.record_frame_deletions([])
        data.deleted_frames = []
        data.record_frame_deletions([3])
        self.assertEqual(data.deletion_generations, {"3": 2})


class EligibilityTest(TestCase):
    def setUp(self):
        from cvat.apps.engine.models import Segment, Task

        self.data = Data.objects.create(
            lakefs_source={"endpoint_url": "origin", "repository": "working"}
        )
        self.task = Task.objects.create(data=self.data, name="snapshot", dimension="2d")
        self.segment = Segment.objects.create(task=self.task, start_frame=0, stop_frame=0)
        self.op = LakeFSPublication(
            destination=LakeFSDataset(identity=["origin", "repo", "main", ""], state={}),
            request={"target": "task", "target_id": self.task.pk},
        )

    def test_only_contributing_jobs_gate_acceptance(self):
        from cvat.apps.engine.models import Job, JobType, ValidationLayout

        api_client = Mock()
        api_client.api.request.return_value.json.return_value = {
            "storage_namespace": "s3://repo/data"
        }
        with patch.object(publisher, "capture_task", return_value=[]):
            with self.assertRaisesRegex(publisher.PublicationError, "completed acceptance"):
                publisher.capture(self.op, api_client)
            Job.objects.create(segment=self.segment, stage="acceptance", state="completed")
            Job.objects.create(segment=self.segment, type=JobType.CONSENSUS_REPLICA)
            self.assertEqual(publisher.capture(self.op, api_client)["selected"], [self.task.pk])
            ValidationLayout.objects.create(task_data=self.data, mode="gt_pool")
            from cvat.apps.engine.models import Segment

            gt_segment = Segment.objects.create(
                task=self.task, start_frame=0, stop_frame=0, type="specific_frames", frames=[0]
            )
            gt = Job.objects.create(segment=gt_segment, type=JobType.GROUND_TRUTH)
            with self.assertRaisesRegex(publisher.PublicationError, "completed acceptance"):
                publisher.capture(self.op, api_client)
            gt.stage, gt.state = "acceptance", "completed"
            gt.save()
            self.assertEqual(publisher.capture(self.op, api_client)["selected"], [self.task.pk])

    def test_converter_failure_aborts_capture(self):
        from cvat.apps.engine.models import Job

        Job.objects.create(segment=self.segment, stage="acceptance", state="completed")
        with patch.object(publisher, "capture_task", side_effect=ValueError("invalid annotation")):
            with self.assertRaisesRegex(ValueError, "invalid annotation"):
                api_client = Mock()
                api_client.api.request.return_value.json.return_value = {
                    "storage_namespace": "s3://repo/data"
                }
                publisher.capture(self.op, api_client)
        self.assertIsNone(self.op.snapshot)


class DestinationStructureTest(TestCase):
    def test_last_test_image_removal_preserves_empty_split(self):
        files = publisher.structure({"entries": {"camera": {"split": "test", "present": False}}})
        self.assertEqual(files["test.txt"], "")
        self.assertIn("test: test.txt", files["data.yaml"])
