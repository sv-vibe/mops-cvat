# SPDX-License-Identifier: MIT

import unittest
from copy import deepcopy

from cvat.apps.dataset_manager.lakefs_policy import (
    OPERATION_KEY,
    adoption_state,
    confirmed_publication,
    expected_splits,
    planned_changes,
    structure,
    verify_split,
)
from cvat.apps.dataset_manager.lakefs_yolo import PublicationError


class DestinationStructureTest(unittest.TestCase):
    def setUp(self):
        self.image = "images/train/a.jpg"
        self.label = "labels/train/a.txt"
        self.objects = {self.image: {"physical_address": "s3://media/a.jpg", "checksum": "abc"}}
        self.state = {
            "entries": {
                "camera": {
                    "image": self.image,
                    "label": self.label,
                    "split": "train",
                    "present": True,
                    "physical": "s3://media/a.jpg",
                    "checksum": "abc",
                }
            },
            "classes": ["cat"],
        }
        self.config = b"path: .\ntrain: train.txt\nnames: [cat]\n"

    def test_last_test_image_removal_preserves_empty_split(self):
        files = structure({"entries": {"camera": {"split": "test", "present": False}}})
        self.assertEqual(files["test.txt"], "")
        self.assertIn("test: test.txt", files["data.yaml"])

    def test_adoption_does_not_mutate_captured_state(self):
        self.state["classes"].append("dog")
        original = deepcopy(self.state)
        previous = adoption_state(self.state, {}, self.config)
        self.assertEqual(previous["classes"], ["cat"])
        self.assertFalse(previous["entries"]["camera"]["present"])
        self.assertEqual(self.state, original)

    def test_only_declared_splits_are_read_and_their_members_must_match(self):
        files = expected_splits(self.objects, self.state, self.config)
        self.assertEqual(files, {"train.txt": "./images/train/a.jpg\n"})
        verify_split("train.txt", b"images/train/a.jpg\n", files["train.txt"])
        for invalid in [None, b"", b"images/train/a.jpg\n" * 2]:
            with self.assertRaisesRegex(PublicationError, "split membership"):
                verify_split("train.txt", invalid, files["train.txt"])

    def test_identity_conflicts_fail_before_planning(self):
        with self.assertRaisesRegex(PublicationError, "class IDs"):
            expected_splits(self.objects, self.state, self.config.replace(b"cat", b"dog"))
        with self.assertRaisesRegex(PublicationError, "Unowned"):
            expected_splits(self.objects | {"other": {}}, self.state, self.config)
        self.objects[self.image]["checksum"] = "changed"
        with self.assertRaisesRegex(PublicationError, "identity"):
            expected_splits(self.objects, self.state, self.config)

    def test_empty_labels_delete_only_existing_objects_and_empty_splits_remain(self):
        plan = {
            "state": self.state,
            "imports": {self.image: "s3://media/a.jpg", "other.jpg": "s3://media/other.jpg"},
            "removals": ["old.txt", "already-removed.txt"],
            "labels": {self.label: "", "absent.txt": ""},
        }
        imports, deletes, writes = planned_changes(
            self.objects | {"old.txt": {}, self.label: {}}, plan
        )
        self.assertEqual(imports, {"other.jpg": "s3://media/other.jpg"})
        self.assertEqual(deletes, {"old.txt", self.label})
        self.assertEqual(writes, structure(self.state))
        self.assertEqual(writes["val.txt"], "")


class RecoveryPolicyTest(unittest.TestCase):
    def commit(self, parent):
        return {
            "metadata": {
                OPERATION_KEY: "operation",
                "cvat-confirmation": "nonce",
                "cvat_expected_base": parent,
            },
            "parents": [parent],
        }

    def test_recover_original_below_copied_metadata(self):
        history = [("later", self.commit("merge")), ("merge", self.commit("base"))]
        self.assertEqual(confirmed_publication(iter(history), "operation", "nonce"), "merge")
        self.assertIsNone(confirmed_publication(history, "operation", "other"))
        self.assertIsNone(confirmed_publication(history, "different", "nonce"))
        self.assertIsNone(confirmed_publication([], "operation", "nonce"))

    def test_wrong_parent_or_merge_cannot_confirm(self):
        for parents in [["different"], ["base", "other"]]:
            history = [("bad", self.commit("base") | {"parents": parents})]
            self.assertIsNone(confirmed_publication(history, "operation", "nonce"))

    def test_missing_base_invalidates_apparent_confirmation(self):
        history = [("merge", self.commit("root")), ("root", {"parents": []})]
        with self.assertRaisesRegex(PublicationError, "first-parent"):
            confirmed_publication(history, "operation", "nonce")
