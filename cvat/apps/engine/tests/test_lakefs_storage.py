# SPDX-License-Identifier: MIT

from unittest.mock import patch

import requests
from django.test import SimpleTestCase
from rest_framework.exceptions import PermissionDenied, ValidationError

from cvat.apps.engine import models
from cvat.apps.engine.cloud_provider import Permissions
from cvat.apps.engine.serializers import CloudStorageWriteSerializer, DataMetaWriteSerializer


class LakeFSStorageTest(SimpleTestCase):
    commit = "a" * 64

    def storage(self, *, role="source", ref="main", **overrides):
        return models.CloudStorage(
            **{
                "provider_type": "LAKEFS",
                "resource": "working",
                "credentials_type": "KEY_SECRET_KEY_PAIR",
                "credentials": "access secret",
                "specific_attributes": f"endpoint_url=http://lakefs.test&ref={ref}&role={role}&prefix=raw/",
                "resolved_commit": self.commit if role == "source" else None,
                **overrides,
            }
        )

    def test_source_reads_the_commit_and_strips_only_the_attachment_root(self):
        storage = self.storage()
        client = storage.get_client()
        with patch.object(client.underlying, "_list_raw_content_on_one_page") as listing:
            listing.return_value = {
                "files": [f"{self.commit}/raw/frames/001_1.jpg"],
                "directories": [],
                "next": "continuation",
            }
            page = client.list_files_on_one_page("frames/", next_token="previous", page_size=2)
            self.assertEqual(
                page,
                {
                    "content": [{"name": "001_1.jpg", "type": "REG"}],
                    "next": "continuation",
                },
            )
            listing.assert_called_once_with(
                f"{self.commit}/raw/frames/", next_token="previous", page_size=2
            )

        self.assertEqual(client.object_key("frames/001_1.jpg"), "raw/frames/001_1.jpg")
        with patch.object(client.api, "request"):
            self.assertEqual(client.supported_actions, {Permissions.READ})
        with self.assertRaises(PermissionDenied):
            client.bulk_delete(["frames/001_1.jpg"])

    def test_snapshot_identity_normalizes_the_endpoint_origin(self):
        source = self.storage(
            specific_attributes="endpoint_url=HTTP://LAKEFS.Test:80/&role=source&ref=main"
        )
        self.assertEqual(source.lakefs_source_identity["endpoint_url"], "http://lakefs.test")

    def test_legacy_storage_response_keeps_its_existing_fields(self):
        from cvat.apps.engine.serializers import CloudStorageReadSerializer

        storage = self.storage(provider_type="AWS_S3_BUCKET", resolved_commit=None)
        for serializer in (CloudStorageReadSerializer, CloudStorageWriteSerializer):
            # Serialize the resolved commit field through DRF's ordinary response path.
            instance = serializer(storage)
            instance.fields.pop("manifests")
            self.assertNotIn("resolved_commit", instance.data)

    def test_publication_endpoint_change_requires_credentials_for_the_new_origin(self):
        storage = self.storage(role="publication")
        update = {
            "specific_attributes": "endpoint_url=https://other.example&role=publication&ref=main"
        }
        for partial_pair in ({}, {"key": "other"}, {"secret_key": "other"}):
            with self.subTest(partial_pair=partial_pair):
                serializer = CloudStorageWriteSerializer(
                    storage, data={**update, **partial_pair}, partial=True
                )
                self.assertFalse(serializer.is_valid())
        serializer = CloudStorageWriteSerializer(
            storage, data={**update, "key": "other", "secret_key": "other"}, partial=True
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_read_only_publication_credentials_do_not_advertise_writes(self):
        client = self.storage(role="publication").get_client()
        forbidden = requests.Response()
        forbidden.status_code = 403
        with patch.object(
            client.api, "request", side_effect=requests.HTTPError(response=forbidden)
        ):
            self.assertNotIn(Permissions.WRITE, client.supported_actions)

    def test_foreign_or_moving_attachment_cannot_reconnect_pinned_data(self):
        source = self.storage()
        data = models.Data(lakefs_source=source.lakefs_source_identity)
        for target in (self.storage(resolved_commit="b" * 64), self.storage(role="publication")):
            with (
                self.subTest(target=target),
                patch.object(models.CloudStorage.objects, "get", return_value=target),
                self.assertRaises(ValidationError),
            ):
                DataMetaWriteSerializer(instance=data).validate_cloud_storage_id(3)

    def test_existing_local_task_cannot_acquire_an_unverified_source_pin(self):
        with (
            patch.object(models.CloudStorage.objects, "get", return_value=self.storage()),
            self.assertRaisesRegex(ValidationError, "not ingested"),
        ):
            DataMetaWriteSerializer(instance=models.Data()).validate_cloud_storage_id(3)

    def test_source_registration_rejects_unsafe_endpoints_and_reserved_refs(self):
        for attrs in (
            "endpoint_url=file:///tmp/test&role=source&ref=main",
            "endpoint_url=https://user:password@example.com&role=source&ref=main",
            "endpoint_url=http://lakefs.test&role=source&ref=../other",
        ):
            serializer = CloudStorageWriteSerializer(
                data={
                    "provider_type": "LAKEFS",
                    "resource": "working",
                    "display_name": "Snapshots",
                    "specific_attributes": attrs,
                    "credentials_type": "KEY_SECRET_KEY_PAIR",
                    "key": "access",
                    "secret_key": "secret",
                }
            )
            with self.subTest(attrs=attrs):
                self.assertFalse(serializer.is_valid())
                self.assertIn("specific_attributes", serializer.errors)

    def test_credential_rotation_accepts_the_original_snapshot_and_rejects_retargeting(self):
        source = self.storage()
        rotation = CloudStorageWriteSerializer(source, data={"secret_key": "new"}, partial=True)
        self.assertTrue(rotation.is_valid(), rotation.errors)
        retarget = CloudStorageWriteSerializer(source, data={"resource": "other"}, partial=True)
        self.assertFalse(retarget.is_valid())
