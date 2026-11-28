# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import json
import os
from contextlib import ExitStack
from io import BytesIO
from time import monotonic, sleep
from urllib.parse import quote, urlencode
from uuid import uuid4

import boto3
import pytest
import requests
from botocore.config import Config
from botocore.exceptions import ClientError
from PIL import Image

from shared.utils.config import (
    MINIO_ENDPOINT_URL,
    MINIO_KEY,
    MINIO_SECRET_KEY,
    get_method,
    post_method,
)

ORIGINALS_BUCKET = "cvat-lakefs-test-originals"


def _s3(endpoint, key, secret):
    return boto3.client(
        "s3",
        region_name="us-east-1",
        endpoint_url=endpoint,
        aws_access_key_id=key,
        aws_secret_access_key=secret,
        config=Config(s3={"addressing_style": "path"}),
    )


class LakeFSTestDataset:
    """Two isolated repositories referring to immutable images outside their managed namespaces."""

    def __init__(self):
        self.endpoint = os.getenv(
            "CVAT_TEST_LAKEFS_URL",
            f"http://localhost:{os.getenv('CVAT_TEST_LAKEFS_PORT', '18000')}",
        ).rstrip("/")
        self.container_endpoint = os.getenv("CVAT_TEST_LAKEFS_CONTAINER_URL", "http://lakefs:8000")
        self.auth = (
            os.getenv("CVAT_TEST_LAKEFS_ACCESS_KEY", "cvat-test-lakefs-key"),
            os.getenv("CVAT_TEST_LAKEFS_SECRET_KEY", "cvat-test-lakefs-secret"),
        )
        self.minio = _s3(MINIO_ENDPOINT_URL, MINIO_KEY, MINIO_SECRET_KEY)
        self.gateway = _s3(self.endpoint, *self.auth)
        unique = uuid4().hex
        self.bucket = f"cvat-lfs-{unique}"
        self.source = f"work-{unique}"
        self.destination = f"dataset-{unique}"
        self.originals = {}
        self.addresses = {}

    def api(self, method, path, **kwargs):
        response = requests.request(
            method,
            self.endpoint + "/api/v1/repositories" + path,
            auth=self.auth,
            timeout=30,
            **kwargs,
        )
        assert response.ok, (response.status_code, response.text)
        return response

    def head(self, repo, branch="main"):
        return self.api("GET", f"/{repo}/branches/{branch}").json()["commit_id"]

    def commit(self, repo, message, branch="main"):
        return self.api(
            "POST", f"/{repo}/branches/{branch}/commits", json={"message": message}
        ).json()["id"]

    def put(self, repo, key, data, branch="main"):
        self.gateway.put_object(Bucket=repo, Key=f"{branch}/{key}", Body=data)

    def read(self, repo, key, ref="main"):
        return self.gateway.get_object(Bucket=repo, Key=f"{ref}/{key}")["Body"].read()

    def stat(self, repo, key, ref="main"):
        return self.api("GET", f"/{repo}/refs/{ref}/objects/stat", params={"path": key}).json()

    def import_images(self, repo, paths, branch="main"):
        endpoint = f"/{repo}/branches/{branch}/import"
        job = self.api(
            "POST", endpoint, json={"paths": paths, "commit": {"message": "Import originals"}}
        ).json()
        deadline = monotonic() + 60
        while monotonic() < deadline:
            status = self.api("GET", endpoint, params={"id": job["id"]}).json()
            assert not status.get("error"), status
            if status["completed"]:
                assert status["ingested_objects"] == len(paths)
                return status["commit"]["id"]
            sleep(0.2)
        pytest.fail(f"lakeFS import did not finish: {job['id']}")

    def attach(self, user, role, *, prefix=None, manifests=()):
        attrs = {"endpoint_url": self.container_endpoint, "role": role, "ref": "main"}
        if prefix:
            attrs["prefix"] = prefix
        response = post_method(
            user,
            "cloudstorages",
            {
                "provider_type": "LAKEFS",
                "resource": self.source if role == "source" else self.destination,
                "display_name": role,
                "credentials_type": "KEY_SECRET_KEY_PAIR",
                "key": self.auth[0],
                "secret_key": self.auth[1],
                "specific_attributes": urlencode(attrs),
                "manifests": list(manifests),
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    def seed(self, cleanup):
        self.minio.create_bucket(Bucket=self.bucket)

        def delete_managed_bucket():
            for page in self.minio.get_paginator("list_objects_v2").paginate(Bucket=self.bucket):
                for obj in page.get("Contents", []):
                    self.minio.delete_object(Bucket=self.bucket, Key=obj["Key"])
            self.minio.delete_bucket(Bucket=self.bucket)

        cleanup.callback(delete_managed_bucket)
        try:
            self.minio.create_bucket(Bucket=ORIGINALS_BUCKET)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "BucketAlreadyOwnedByYou":
                raise
        for repo in (self.source, self.destination):
            self.api(
                "POST",
                "",
                json={
                    "name": repo,
                    "storage_namespace": f"s3://{self.bucket}/{repo}",
                    "default_branch": "main",
                },
            )
            cleanup.callback(self.api, "DELETE", "/" + repo)
        paths = []
        manifest = [{"version": "1.1"}, {"type": "images"}]
        for camera, color in (("camera-a", "red"), ("camera-b", "blue")):
            name = f"{camera}/001"
            path = name + ".jpg"
            image = BytesIO()
            Image.new("RGB", (64, 48), color).save(image, format="JPEG")
            key = f"immutable/{self.source}/{path}"
            data = image.getvalue()
            self.originals[path] = data
            self.addresses[path] = f"s3://{ORIGINALS_BUCKET}/{key}"
            self.minio.put_object(
                Bucket=ORIGINALS_BUCKET, Key=key, Body=data, ContentType="image/jpeg"
            )
            cleanup.callback(self.minio.delete_object, Bucket=ORIGINALS_BUCKET, Key=key)
            paths.append({"type": "object", "path": self.addresses[path], "destination": path})
            manifest.append({"name": name, "extension": ".jpg", "width": 64, "height": 48})
        self.import_images(self.source, paths)
        self.put(
            self.source, "manifest.jsonl", "".join(json.dumps(line) + "\n" for line in manifest)
        )
        self.commit(self.source, "Add manifest")


@pytest.fixture
def lakefs_dataset():
    dataset = LakeFSTestDataset()
    with ExitStack() as cleanup:
        dataset.seed(cleanup)
        yield dataset


def wait_for_request(user, rq_id):
    deadline = monotonic() + 120
    while monotonic() < deadline:
        response = get_method(user, "requests/" + quote(rq_id, safe=""))
        assert response.ok, response.text
        result = response.json()
        if result["status"] in ("finished", "failed"):
            return result
        sleep(0.2)
    pytest.fail(f"Request {rq_id} did not finish")
