# SPDX-License-Identifier: MIT

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import BinaryIO
from urllib.parse import quote, urlsplit

import requests
from rest_framework.exceptions import PermissionDenied, ValidationError

from cvat.apps.engine.cloud_provider import (
    Credentials,
    Permissions,
    S3CloudStorageClient,
    Status,
    SubdirectoryCloudStorageClient,
)
from cvat.utils.http import PROXIES_FOR_UNTRUSTED_URLS, make_requests_session
from cvat.utils.paths import problem_with_untrusted_path


def validate_attributes(attributes: dict[str, str]) -> None:
    def invalid(message: str):
        raise ValidationError({"specific_attributes": message})

    try:
        endpoint = urlsplit(attributes.get("endpoint_url", ""))
        if (
            endpoint.scheme not in {"http", "https"}
            or not endpoint.hostname
            or endpoint.username is not None
            or endpoint.password is not None
            or endpoint.path not in {"", "/"}
            or endpoint.query
            or endpoint.fragment
            or endpoint.port == 0
        ):
            invalid("Specify the lakeFS HTTP(S) origin in endpoint_url.")
    except ValueError:
        invalid("Invalid lakeFS endpoint_url.")
    if attributes.get("role") not in {"source", "publication"}:
        invalid("The lakeFS role must be source or publication.")
    ref = attributes.get("ref", "")
    if not ref or ref in {".", ".."} or not re.fullmatch(r"[a-zA-Z0-9_.-]+", ref):
        invalid("Specify a lakeFS branch, tag or commit ID in ref.")
    if prefix := attributes.get("prefix"):
        if problem := problem_with_untrusted_path(prefix, allow_trailing_slash=True):
            invalid(f"Invalid root prefix: {problem}.")


def normalize_origin(endpoint_url: str) -> str:
    """Canonical identity for a validated HTTP origin."""
    endpoint = urlsplit(endpoint_url)
    host = endpoint.hostname
    if ":" in host:
        host = f"[{host}]"
    port = endpoint.port
    if port is not None and port != {"http": 80, "https": 443}[endpoint.scheme]:
        host = f"{host}:{port}"
    return f"{endpoint.scheme}://{host}"


class LakeFSAPI:
    """Repository-scoped lakeFS v1 REST API."""

    def __init__(self, endpoint, repository, credentials, *, is_trusted=False):
        self.base_url = f"{endpoint.rstrip('/')}/api/v1/repositories/{quote(repository, safe='')}"
        self._session = make_requests_session()
        self._session.auth = (credentials.key, credentials.secret_key)
        self._proxies = None if is_trusted else PROXIES_FOR_UNTRUSTED_URLS

    def request(self, method: str, path: str, **kwargs) -> requests.Response:
        url = self.base_url if not path else f"{self.base_url}/{path.lstrip('/')}"
        response = self._session.request(
            method, url, proxies=self._proxies, timeout=(5, 60), allow_redirects=False, **kwargs
        )
        if response.is_redirect:
            raise requests.HTTPError("Unexpected redirect from lakeFS", response=response)
        response.raise_for_status()
        return response

    def head(self, branch: str) -> str:
        return self.request("GET", f"branches/{quote(branch, safe='')}").json()["commit_id"]

    def resolve(self, ref: str) -> str:
        log = self.request(
            "GET", f"refs/{quote(ref, safe='')}/commits", params={"amount": 1}
        ).json()
        results = log["results"]
        if not results or not re.fullmatch(r"[0-9a-f]{64}", results[0]["id"]):
            raise ValidationError({"specific_attributes": "The source ref has no committed head."})
        return results[0]["id"]

    def stat(self, ref: str, key: str) -> dict:
        return self.request(
            "GET", f"refs/{quote(ref, safe='')}/objects/stat", params={"path": key}
        ).json()


class LakeFSStorageClient(SubdirectoryCloudStorageClient):
    """The lakeFS gateway uses repository/ref/key, while CVAT uses root-relative keys."""

    def __init__(
        self,
        resource: str,
        credentials: Credentials,
        attributes: dict[str, str],
        *,
        resolved_commit: str | None,
        is_trusted: bool,
    ):
        validate_attributes(attributes)
        self.role = attributes["role"]
        self.root = attributes.get("prefix", "").rstrip("/")
        endpoint = normalize_origin(attributes["endpoint_url"])
        self.api = LakeFSAPI(endpoint, resource, credentials, is_trusted=is_trusted)
        self.ref = attributes["ref"]
        if self.role == "source":
            try:
                self.ref = resolved_commit or self.api.resolve(self.ref)
            except requests.RequestException as exc:
                raise ValidationError(
                    {"specific_attributes": "Cannot resolve the committed lakeFS source ref."}
                ) from exc

        super().__init__(
            S3CloudStorageClient(
                resource,
                access_key_id=credentials.key,
                secret_key=credentials.secret_key,
                endpoint_url=endpoint,
                region="us-east-1",
                is_trusted=is_trusted,
            ),
            f"{self.ref}/{self.root}" if self.root else self.ref,
        )

    def object_key(self, logical_key: str) -> str:
        if logical_key and (
            problem := problem_with_untrusted_path(logical_key, allow_trailing_slash=True)
        ):
            raise ValidationError(f"Invalid lakeFS object key: {problem}")
        return f"{self.root}/{logical_key}" if self.root else logical_key

    def _map_key(self, key: str) -> str:
        return f"{self.ref}/{self.object_key(key)}"

    def get_status(self) -> Status:
        try:
            if self.role == "source":
                self.api.request("GET", f"commits/{self.ref}")
            else:
                self.api.head(self.ref)
                if not self._can_stage():
                    return Status.FORBIDDEN
        except requests.HTTPError as exc:
            if exc.response.status_code in {401, 403}:
                return Status.FORBIDDEN
            if exc.response.status_code == 404:
                return Status.NOT_FOUND
            raise
        except (requests.ConnectionError, requests.Timeout):
            return Status.NOT_FOUND
        return Status.AVAILABLE

    def _permitted(self, endpoint: str, **params) -> bool:
        try:
            self.api.request("GET", endpoint, params=params)
        except requests.HTTPError as exc:
            if exc.response.status_code in {401, 403, 404}:
                return False
            raise
        return True

    def _can_stage(self) -> bool:
        return self._permitted(
            f"branches/{quote(self.ref, safe='')}/objects/stage_allowed",
            path=self.object_key("data.yaml"),
        )

    @property
    def supported_actions(self):
        actions = set()
        if self._permitted(
            f"refs/{quote(self.ref, safe='')}/objects/ls", amount=1, prefix=self.object_key("")
        ):
            actions.add(Permissions.READ)
        if self.role == "publication" and self._can_stage():
            actions.add(Permissions.WRITE)
        return actions

    def _require_publication_branch(self):
        if self.role != "publication":
            raise PermissionDenied("Committed lakeFS source attachments are read-only.")

    def upload_fileobj(self, file_obj: BinaryIO, key: str, /) -> None:
        self._require_publication_branch()
        super().upload_fileobj(file_obj, key)

    def upload_file(self, file_path: Path, key: str | None = None, /) -> None:
        self._require_publication_branch()
        super().upload_file(file_path, key or file_path.name)

    def bulk_delete(self, files: Sequence[str]) -> None:
        self._require_publication_branch()
        super().bulk_delete(files)

    def first_image(self) -> str | None:
        from .media_extractors import get_mime

        paginator = self.underlying._client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.underlying.name, Prefix=self._map_key("")):
            for entry in page.get("Contents", []):
                key = self._unmap_key(entry["Key"])
                if get_mime(key) == "image":
                    return key
        return None

    def validate_manifest_objects(self, keys: Sequence[str]) -> None:
        # Manifest-backed tasks may create chunks lazily. Reject missing objects at creation.
        def check(key: str):
            if self.get_file_status(key) != Status.AVAILABLE:
                raise ValidationError(f"File '{key}' is unavailable at lakeFS commit {self.ref}.")

        self._in_parallel(check, keys)
