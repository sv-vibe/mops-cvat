# SPDX-License-Identifier: MIT
"""Capture, publish and recover a single version of a plain-file YOLO dataset."""

import hashlib
import json
import logging
import time
from copy import deepcopy
from urllib.parse import quote
from uuid import uuid4

import requests
from django.conf import settings
from django.db import OperationalError, connection, transaction

from cvat.apps.dataset_manager.lakefs_policy import (
    OPERATION_KEY,
    adoption_state,
    confirmed_publication,
    expected_splits,
    planned_changes,
    verify_split,
)
from cvat.apps.dataset_manager.lakefs_yolo import PublicationError, capture_task, plan_changes
from cvat.apps.dataset_manager.task import TaskAnnotation
from cvat.apps.engine.lakefs import normalize_origin
from cvat.apps.engine.models import CloudStorage, LakeFSDataset, LakeFSPublication, Task

log = logging.getLogger(__name__)

GUARD_PATH = "_lakefs_actions/cvat-yolo-publish.yaml"
GUARD_ERROR = "CVAT_PUBLISH_HEAD_CHANGED"
GUARD = b"""name: CVAT expected base
on:
  pre-merge:
    branches: ["*"]
hooks:
  - id: cvat_base
    type: lua
    properties:
      script: |
        local expected = action.commit.metadata["cvat_expected_base"]
        if expected and expected ~= action.commit.parents[1] then
          error("CVAT_PUBLISH_HEAD_CHANGED")
        end
"""


def guard_rejected(exc):
    return exc.response.status_code == 412 and GUARD_ERROR in exc.response.text


def verify_merge_guard(api, head, branch, message):
    # Hooks are selected from the source tree. Probe a private target before depending on
    # this action: servers with actions disabled would otherwise accept a stale merge.
    current = missing_ok(api.request, "GET", f"refs/{head}/objects", params={"path": GUARD_PATH})
    if current is None:
        api.request(
            "POST",
            f"branches/{branch}/objects",
            params={"path": GUARD_PATH},
            files={"content": ("guard.yaml", GUARD)},
        )
        api.request("POST", f"branches/{branch}/commits", json={"message": message})
    elif current.content != GUARD:
        raise PublicationError(f"Conflicting lakeFS action at {GUARD_PATH}")
    prepared = api.head(branch)
    action = api.request("GET", f"refs/{prepared}/objects", params={"path": GUARD_PATH}).content
    if action != GUARD:
        raise PublicationError("The expected pre-merge action is absent from the prepared commit")
    probe = branch + "-probe"
    api.request("POST", "branches", json={"source": head, "name": probe})
    try:
        api.request(
            "POST",
            f"refs/{prepared}/merge/{probe}",
            json={
                "message": message,
                "metadata": {"cvat_expected_base": "guard-probe"},
                "squash_merge": True,
            },
        )
    except requests.HTTPError as exc:
        if guard_rejected(exc):
            return prepared
        raise
    raise PublicationError("The publication repository requires lakeFS pre-merge Lua actions")


def destination_identity(storage):
    attrs = storage.get_specific_attributes()
    if storage.provider_type != "LAKEFS" or attrs.get("role") != "publication":
        raise PublicationError("Plain files require a lakeFS publication storage")
    if attrs.get("prefix", "").split("/")[0] == "_lakefs_actions":
        raise PublicationError("The lakeFS actions directory cannot be a dataset root")
    return [
        normalize_origin(attrs["endpoint_url"]),
        storage.resource,
        attrs["ref"],
        attrs.get("prefix", "").strip("/"),
    ]


def register(publication_id, storage, *, target, target_id, user_id):
    identity = destination_identity(storage)
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    binding = {"storage": storage.pk, "target": target, "target_id": target_id, "user_id": user_id}
    with transaction.atomic():
        destination, _ = LakeFSDataset.objects.get_or_create(
            key=key, defaults={"identity": identity}
        )
        op, _ = LakeFSPublication.objects.get_or_create(
            pk=publication_id, defaults={"destination": destination, "request": binding}
        )
        if op.request != binding or op.destination_id != destination.pk:
            raise PublicationError("Publication ID is already bound to another export")


def client_for(op):
    storage = CloudStorage.objects.get(pk=op.request["storage"])
    if destination_identity(storage) != op.destination.identity:
        raise PublicationError("Publication storage changed since submission")
    return storage.get_client()


def capture(op, client):
    direct = op.request["target"] == "task"
    pk = op.request["target_id"]
    ids = (
        [pk]
        if direct
        else list(Task.objects.filter(project_id=pk).order_by("pk").values_list("pk", flat=True))
    )
    previous = op.destination.state
    owners = deepcopy(previous.get("label_owners", {}))
    selected, skipped, frames = [], [], []
    namespace = None
    for task_id in ids:
        annotation = (
            TaskAnnotation(task_id)
            if Task.objects.filter(pk=task_id, data__isnull=False).exists()
            else None
        )
        jobs = list(annotation.db_jobs.values_list("stage", "state")) if annotation else []
        if not jobs or any(pair != ("acceptance", "completed") for pair in jobs):
            if direct:
                raise PublicationError(
                    f"Task {pk} needs contributing jobs with completed acceptance"
                )
            skipped.append(task_id)
            continue
        selected.append(task_id)
        source = annotation.db_task.data.lakefs_source
        if not source:
            raise PublicationError(f"Task {task_id} requires a pinned lakeFS source")
        endpoint, repository = op.destination.identity[:2]
        if source["endpoint_url"] == endpoint:
            if source["repository"] == repository:
                raise PublicationError("Use separate working and publication repositories")
        elif source["endpoint_url"] not in {
            normalize_origin(url) for url in settings.CVAT_LAKEFS_SOURCE_ENDPOINTS
        }:
            raise PublicationError(f"Task {task_id} uses an unapproved external lakeFS server")
        if namespace is None:
            namespace = client.api.request("GET", "").json()["storage_namespace"]
        frames.extend(
            capture_task(annotation, owners, settings.CVAT_LAKEFS_ORIGINALS_PREFIXES, namespace)
        )
    plan = plan_changes(previous, frames)
    plan["state"]["label_owners"] = owners
    plan.update(selected=selected, skipped=skipped)
    return plan


def missing_ok(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except requests.HTTPError as exc:
        if exc.response.status_code != 404:
            raise
        return None


class RepositoryTree:
    def __init__(self, client, prefix):
        self.client = client
        self.api = client.api
        self.prefix = prefix + "/" if prefix else ""

    def read(self, ref, path):
        response = missing_ok(
            self.api.request,
            "GET",
            f"refs/{quote(ref, safe='')}/objects",
            params={"path": self.prefix + path},
        )
        return response.content if response is not None else None

    def pages(self, route, **params):
        params.update(delimiter="", amount=1000)
        while True:
            page = self.api.request("GET", route, params=params).json()
            yield from page["results"]
            if not page["pagination"]["has_more"]:
                return
            params["after"] = page["pagination"]["next_offset"]

    def inventory(self, ref):
        objects = {}
        for obj in self.pages(f"refs/{ref}/objects/ls", prefix=self.prefix):
            if obj["path_type"] != "object" or not obj["path"].startswith(self.prefix):
                raise PublicationError("Unexpected object listing for dataset root")
            if not self.prefix and obj["path"].startswith("_lakefs_actions/"):
                continue
            objects[obj["path"][len(self.prefix) :]] = obj
        return objects

    def verify_prepared(self, head, prepared, plan, imports, deletes, writes):
        allowed = {self.prefix + path for path in (imports.keys() | deletes | writes.keys())}
        allowed.add(GUARD_PATH)
        for change in self.pages(f"refs/{head}/diff/{prepared}", type="two_dot"):
            if change["path"] not in allowed:
                raise PublicationError(f"Unexpected change in prepared commit at {change['path']}")
        inventory = self.inventory(prepared)
        self.verify_structure(prepared, inventory, plan["state"])
        if remaining := inventory.keys() & deletes:
            raise PublicationError(f"Prepared removals are still present: {sorted(remaining)}")
        for path, value in writes.items():
            if self.read(prepared, path) != value.encode():
                raise PublicationError(f"Prepared object changed at {path}")

    def verify_adoption(self, head, objects, state):
        config = self.read(head, "data.yaml")
        candidate = adoption_state(state, objects, config)
        self._verify_contents(head, objects, candidate, config)

    def verify_structure(self, ref, objects, state):
        self._verify_contents(ref, objects, state, self.read(ref, "data.yaml"))

    def _verify_contents(self, ref, objects, state, config):
        for path, expected in expected_splits(objects, state, config).items():
            verify_split(path, self.read(ref, path), expected)

    def changes(self, head, previous, plan):
        objects = self.inventory(head)
        established = previous.get("entries") or previous.get("classes")
        if established:
            self.verify_structure(head, objects, previous)
        elif objects:
            self.verify_adoption(head, objects, plan["state"])
        elif not plan["state"]["entries"]:
            return {}, set(), {}
        imports, deletes, candidates = planned_changes(objects, plan)
        writes = {
            path: value
            for path, value in candidates.items()
            if self.read(head, path) != value.encode()
        }
        return imports, deletes, writes

    def apply(self, branch, imports, deletes, writes, message):
        if imports:
            route = f"branches/{branch}/import"
            paths = [
                {"type": "object", "path": uri, "destination": self.prefix + path}
                for path, uri in imports.items()
            ]
            job = self.api.request(
                "POST", route, json={"paths": paths, "commit": {"message": message}}
            ).json()["id"]
            deadline = time.monotonic() + 300
            while True:
                status = self.api.request("GET", route, params={"id": job}).json()
                if status.get("error"):
                    raise PublicationError(f"Image import failed: {status['error']}")
                if status["completed"]:
                    break
                if time.monotonic() >= deadline:
                    raise PublicationError("Image import timed out. Retry the publication.")
                time.sleep(0.25)
            for path, uri in imports.items():
                obj = self.api.stat(branch, self.prefix + path)
                if obj["physical_address"] != uri:
                    raise PublicationError(f"Import did not preserve physical identity for {path}")
        route = f"branches/{branch}/objects"
        for path in sorted(deletes):
            self.api.request("DELETE", route, params={"path": self.prefix + path})
        for path, content in writes.items():
            self.api.request(
                "POST",
                route,
                params={"path": self.prefix + path},
                files={"content": ("file", content.encode())},
            )
        if deletes or writes:
            self.api.request("POST", f"branches/{branch}/commits", json={"message": message})


def first_parent_history(api, head, base):
    current = head
    while current != base:
        commit = api.request("GET", f"commits/{current}").json()
        yield current, commit
        current = commit["parents"][0]


def prepare(requested):
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        destination = LakeFSDataset.objects.select_for_update().get(pk=requested.destination_id)
        ops = LakeFSPublication.objects.filter(destination=destination)
        op = ops.get(pk=requested.pk)
        if op.result is not None:
            return op, None
        # Finish an already captured operation before computing another task's baselines.
        op = (
            ops.filter(snapshot__isnull=False, result__isnull=True).order_by("created").first()
            or op
        )
        op.destination = destination
        # The submitting caller has authorized this destination attachment. It may be
        # a replacement for one that was removed after the earlier operation captured.
        client = client_for(requested)
        if op.snapshot is None:
            op.snapshot = capture(op, client)
            op.snapshot["confirmation"] = uuid4().hex
            if not op.snapshot["selected"]:
                op.result = {
                    "outcome": "nothing_eligible",
                    "commit_id": None,
                    "skipped_task_ids": op.snapshot["skipped"],
                }
                op.save(update_fields=["snapshot", "result"])
                return op, None
            op.base = client.api.head(destination.identity[2])
            if not destination.state.get("entries"):
                tree = RepositoryTree(client, destination.identity[3])
                if objects := tree.inventory(op.base):
                    tree.verify_adoption(op.base, objects, op.snapshot["state"])
        branch = f"cvat-{op.pk.hex}-{uuid4().hex[:12]}"
        # Force waiters using a repeatable-read snapshot to observe this capture on a retry.
        destination.save(update_fields=["state"])
        op.branches = [*op.branches, branch, branch + "-probe"]
        op.save(update_fields=["base", "snapshot", "branches"])
        return op, branch


class HeadChanged(Exception):
    pass


def apply_and_confirm(op, branch, *, authorized_request=None):
    with transaction.atomic():
        destination = LakeFSDataset.objects.select_for_update().get(pk=op.destination_id)
        op.refresh_from_db()
        if op.result is not None:
            return
        client = client_for(authorized_request or op)
        api = client.api
        target = destination.identity[2]
        target_path = quote(target, safe="")
        tree = RepositoryTree(client, destination.identity[3])
        head = api.head(target)
        commit = confirmed_publication(
            first_parent_history(api, head, op.base), str(op.pk), op.snapshot["confirmation"]
        )
        outcome = "published"
        if commit is None:
            dirty = api.request("GET", f"branches/{target_path}/diff", params={"amount": 1}).json()
            if dirty["results"]:
                raise PublicationError(
                    "Destination contains uncommitted changes. Retry after they are resolved."
                )
            imports, deletes, writes = tree.changes(head, destination.state, op.snapshot)
            if imports or deletes or writes:
                api.request("POST", "branches", json={"name": branch, "source": head})
                message = f"Publish CVAT YOLO dataset {op.pk}"
                tree.apply(branch, imports, deletes, writes, message)
                # Verify the complete prepared tree, including imported checksums, before merge.
                prepared = verify_merge_guard(api, head, branch, message)
                tree.verify_prepared(head, prepared, op.snapshot, imports, deletes, writes)
                if api.head(target) != head:
                    raise HeadChanged()
                try:
                    merged = api.request(
                        "POST",
                        f"refs/{prepared}/merge/{target_path}",
                        json={
                            "message": message,
                            "metadata": {
                                OPERATION_KEY: str(op.pk),
                                "cvat_expected_base": head,
                                "cvat-confirmation": op.snapshot["confirmation"],
                            },
                            "squash_merge": True,
                        },
                    ).json()
                except requests.HTTPError as exc:
                    if exc.response.status_code == 409 or guard_rejected(exc):
                        raise HeadChanged() from exc
                    raise
                commit = merged["reference"]
            else:
                if api.head(target) != head:
                    raise HeadChanged()
                commit = head
                outcome = "unchanged"
        destination.state = op.snapshot["state"]
        destination.save(update_fields=["state"])
        op.result = {
            "outcome": outcome,
            "commit_id": commit,
            "skipped_task_ids": op.snapshot["skipped"],
        }
        op.save(update_fields=["result"])


def cleanup_confirmed(op, authorized_request):
    if not op.branches:
        return
    try:
        api = client_for(authorized_request).api
    except (CloudStorage.DoesNotExist, PublicationError):
        return
    remaining = []
    for private in op.branches:
        try:
            missing_ok(api.request, "DELETE", f"branches/{private}")
        except requests.RequestException:
            remaining.append(private)
            log.warning(
                "Unable to clean up confirmed publication branch %s", private, exc_info=True
            )
    LakeFSPublication.objects.filter(pk=op.pk, result__isnull=False).update(branches=remaining)


def publish(publication_id):
    requested = LakeFSPublication.objects.get(pk=publication_id)
    conflicts = 0
    while True:
        try:
            op, branch = prepare(requested)
            if branch:
                apply_and_confirm(op, branch, authorized_request=requested)
            op.refresh_from_db()
            cleanup_confirmed(op, requested)
            if op.pk == requested.pk:
                return op.result
        except OperationalError as exc:
            if (
                getattr(exc.__cause__, "pgcode", None) != "40001"
                and getattr(exc.__cause__, "sqlstate", None) != "40001"
            ):
                raise
            conflicts += 1
            if conflicts >= 5:
                raise PublicationError(
                    "Concurrent publications are busy. Retry this publication."
                ) from exc
        except HeadChanged:
            conflicts += 1
            if conflicts >= 3:
                raise PublicationError(
                    "Destination kept advancing. Retry this publication."
                ) from None
