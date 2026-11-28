# SPDX-License-Identifier: MIT

import unittest

from cvat.apps.dataset_manager.lakefs_yolo import Frame, PublicationError, plan_changes


def frame(
    task=1, path="camera-a/001.jpg", rows="0 0.500000 0.500000 0.250000 0.250000\n", **overrides
):
    fields = dict(
        task=task,
        frame=0,
        endpoint="https://source",
        repository="working",
        key=path,
        commit="abc",
        physical="s3://originals/" + path,
        checksum="123",
        relative=path,
        split="train",
        rows=rows,
        classes=["cat"],
        deletion=0,
    )
    return Frame(**(fields | overrides))


class PublicationChangesTest(unittest.TestCase):
    def test_paths_and_collisions(self):
        frames = [frame(path=p) for p in ["a/001.jpg", "b/001.jpg", "a/001_1.jpg"]]
        plan = plan_changes({}, frames)
        self.assertEqual(
            set(plan["labels"]),
            {"labels/train/a/001.txt", "labels/train/b/001.txt", "labels/train/a/001_1.txt"},
        )
        with self.assertRaisesRegex(PublicationError, "collision"):
            plan_changes(plan["state"], [frame(path="a/001.png")])
        with self.assertRaises(PublicationError):
            plan_changes({}, [frame(path="../a.jpg")])

    def test_overlap_and_baselines(self):
        first = frame()
        second = frame(task=2)
        initial = plan_changes({}, [first, second])
        self.assertEqual(len(initial["state"]["entries"]), 1)
        self.assertEqual(plan_changes(initial["state"], [first])["labels"], {})
        clear = frame(task=2, rows="")
        self.assertEqual(
            plan_changes(initial["state"], [clear])["labels"], {"labels/train/camera-a/001.txt": ""}
        )
        with self.assertRaisesRegex(PublicationError, "1.*2"):
            plan_changes({}, [first, clear])

    def test_deletion_is_acknowledged_per_task_and_generation(self):
        initial = plan_changes({}, [frame()])
        removed = plan_changes(initial["state"], [frame(deletion=1)])
        self.assertEqual(
            set(removed["removals"]),
            {"images/train/camera-a/001.jpg", "labels/train/camera-a/001.txt"},
        )
        restored = plan_changes(removed["state"], [frame(task=2)])
        self.assertEqual(len(restored["imports"]), 1)
        self.assertEqual(len(restored["labels"]), 1)
        self.assertFalse(plan_changes(restored["state"], [frame(deletion=1)])["removals"])
        self.assertTrue(plan_changes(restored["state"], [frame(deletion=2)])["removals"])
        with self.assertRaisesRegex(PublicationError, "media"):
            plan_changes(
                restored["state"],
                [frame(task=3, physical="s3://originals/replacement", deletion=1)],
            )

    def test_unchanged_rows_across_class_order_and_commits(self):
        initial = plan_changes({}, [frame()])
        again = plan_changes(
            initial["state"],
            [
                frame(
                    commit="new",
                    classes=["dog", "cat"],
                    rows="1 0.500000 0.500000 0.250000 0.250000\n",
                )
            ],
        )
        self.assertEqual(again["state"]["classes"], ["cat", "dog"])
        self.assertFalse(again["labels"])
        with self.assertRaisesRegex(PublicationError, "media"):
            plan_changes(initial["state"], [frame(physical="s3://other/copy")])
