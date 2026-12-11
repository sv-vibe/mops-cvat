"""Regression coverage for the persisted demo watcher lifecycle."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("CVAT_PASSWORD", "test")
import workflow


class WatcherLifecycle(unittest.TestCase):
    def test_unchanged_restart_then_edited_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            config, receipt = directory / "workflow.json", directory / "receipt.json"
            config.write_text(json.dumps({"auto_token": "assignment", "job": 1, "prepared": 2, "target": 3}))
            with patch.object(workflow, "FILE", config), patch.object(workflow, "RECEIPT", receipt), \
                 patch.object(workflow.time, "sleep", side_effect=StopIteration), \
                 patch.object(workflow, "accepted", side_effect=[True, True, False, True]), \
                 patch.object(workflow, "publish", side_effect=["rq1", "rq2"]) as publish, \
                 patch.object(workflow, "wait_cvat", side_effect=[
                     {"publication_result": {"outcome": "unchanged", "commit_id": "original"}},
                     {"publication_result": {"outcome": "published", "commit_id": "edited"}},
                 ]):
                for call in range(4):
                    with self.assertRaises(StopIteration):
                        workflow.auto_export()
                    saved = workflow.read_receipt()
                    if call == 0:
                        first = saved
                        self.assertEqual((saved["commit"], saved["request"]), ("original", "rq1"))
                    elif call == 1:
                        self.assertEqual(saved, first)
                        self.assertEqual(publish.call_count, 1)
                    elif call == 2:
                        self.assertNotIn("commit", saved)
                        self.assertNotEqual(saved["token"], first["token"])
                    else:
                        self.assertEqual((saved["commit"], saved["request"]), ("edited", "rq2"))
                        self.assertEqual(publish.call_count, 2)
                        self.assertNotEqual(publish.call_args_list[0], publish.call_args_list[1])


if __name__ == "__main__":
    unittest.main()
