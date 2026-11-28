# SPDX-License-Identifier: MIT
"""Plan one destination update from a consistent snapshot of converted task frames."""

import hashlib
import json
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath


class PublicationError(ValueError):
    pass


def relative_path(value: str) -> str:
    if (
        not value
        or PureWindowsPath(value).drive
        or any(part in {"", ".", ".."} for part in value.split("/"))
        or any(c in value for c in "\\\r\n\0")
    ):
        raise PublicationError(f"Invalid dataset-relative path {value!r}")
    return value


@dataclass(frozen=True)
class Frame:
    task: int
    frame: int
    endpoint: str
    repository: str
    key: str
    commit: str
    relative: str
    split: str
    physical: str
    checksum: str
    rows: str
    classes: list[str]
    deletion: int

    @property
    def identity(self):
        return json.dumps([self.endpoint, self.repository, relative_path(self.key)])

    def mapping(self):
        path = relative_path(self.relative)
        if self.split not in {"train", "val", "test"}:
            raise PublicationError(f"Unsupported YOLO split {self.split!r}")
        return {
            "image": f"images/{self.split}/{path}",
            "label": f"labels/{self.split}/{PurePosixPath(path).with_suffix('.txt')}",
            "split": self.split,
            "commit": self.commit,
            "physical": self.physical,
            "checksum": self.checksum,
            "present": False,
        }

    def canonical_rows(self, classes):
        rows = []
        for line in self.rows.splitlines():
            index, *coordinates = line.split()
            if len(coordinates) != 4 or not index.isdecimal():
                raise PublicationError(f"Invalid detection row for {self.key}")
            rows.append(
                " ".join([str(classes.index(self.classes[int(index)])), *coordinates]) + "\n"
            )
        return "".join(sorted(rows))


def plan_changes(previous: dict, frames: list[Frame]) -> dict:
    state = deepcopy(previous)
    entries = state.setdefault("entries", {})
    classes = state.setdefault("classes", [])
    baselines = state.setdefault("baselines", {})
    occupied = {entry[field]: key for key, entry in entries.items() for field in ("image", "label")}
    labels, imports, removals = {}, {}, []
    by_source = defaultdict(list)
    for frame in frames:
        by_source[frame.identity].append(frame)
        if frame.deletion:
            continue
        for name in frame.classes:
            if name not in classes:
                classes.append(name)

    for source, group in by_source.items():
        entry = entries.get(source)
        included = [f for f in group if not f.deletion]
        for frame in included:
            mapping = frame.mapping()
            if entry is None:
                for field in ("image", "label"):
                    path = mapping[field]
                    if path in occupied and occupied[path] != source:
                        raise PublicationError(
                            f"Output path collision at {path}: {source}, {occupied[path]}"
                        )
                    occupied[path] = source
                entry = entries[source] = mapping
            if any(entry[field] != mapping[field] for field in ("physical", "checksum", "split")):
                raise PublicationError(f"Changed source media or split for {frame.key}")

        deletes = []
        writes = {}
        for frame in group:
            baseline = baselines.setdefault(str(frame.task), {}).setdefault(source, {})
            if frame.deletion:
                if frame.deletion > baseline.get("deletion", 0):
                    if entry and (entry["physical"], entry["checksum"]) != (
                        frame.physical,
                        frame.checksum,
                    ):
                        raise PublicationError(
                            f"Changed source media for deleted frame {frame.key}"
                        )
                    deletes.append(frame.task)
                    baseline["deletion"] = frame.deletion
                continue
            rows = frame.canonical_rows(classes)
            digest = hashlib.sha256(rows.encode()).hexdigest()
            if not entry["present"] or not rows or baseline.get("digest") != digest:
                writes[frame.task] = rows
            baseline["digest"] = digest

        if (deletes and included) or len(set(writes.values())) > 1:
            ids = sorted(set(deletes) | ({f.task for f in included} if deletes else set(writes)))
            raise PublicationError(
                f"Conflicting edits to {group[0].key} by tasks {ids}. Publish individually."
            )
        if entry and deletes and entry["present"]:
            removals.extend([entry["image"], entry["label"]])
            entry["present"] = False
        if included:
            if not entry["present"]:
                imports[entry["image"]] = entry["physical"]
                entry["present"] = True
            if writes:
                labels[entry["label"]] = next(iter(writes.values()))

    return {"state": state, "labels": labels, "imports": imports, "removals": removals}


def capture_task(annotation, label_owners, allowed_prefixes, destination_namespace):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    import yaml

    from cvat.apps.dataset_manager.bindings import TaskData
    from cvat.apps.dataset_manager.formats.yolo import export_yolo_directory

    task = annotation.db_task
    data = task.data
    source = data.lakefs_source
    if not source or not data.cloud_storage_id or hasattr(data, "video") or task.dimension != "2d":
        raise PublicationError(f"Task {task.pk} requires pinned lakeFS 2D images")
    split = {"": "train", "default": "train", "valid": "val", "validation": "val"}.get(
        task.subset, task.subset
    )
    if split not in {"train", "val", "test"}:
        raise PublicationError(f"Unsupported YOLO split {split!r}")
    schema_owner = f"project-{task.project_id}" if task.project_id else f"task-{task.pk}"
    schema = {str(pk): name for pk, name in task.get_labels().values_list("pk", "name")}
    for pk, name in label_owners.get(schema_owner, {}).items():
        if schema.get(pk) != name:
            raise PublicationError(f"Published class {name!r} was renamed or removed")
    annotation.init_from_db(streaming=True)
    task_data = TaskData(annotation_ir=annotation.ir_data, db_task=task)
    included = task_data.get_included_frames()
    if included:
        label_owners[schema_owner] = schema
    deleted = set(data.deleted_frames)
    images = [image for image in data.images.all() if not image.is_placeholder]
    # Reject ambiguous item IDs before Datumaro opens any output paths.
    label_paths = set()
    for image in images:
        relative_path(image.path)
        if task_data.rel_frame_id(image.frame) in included:
            label = str(PurePosixPath(image.path).with_suffix(".txt"))
            if label in label_paths:
                raise PublicationError(f"Output label collision at {label}")
            label_paths.add(label)

    client = data.cloud_storage.get_client()
    source_namespace = client.api.request("GET", "").json()["storage_namespace"]
    with TemporaryDirectory() as temp:
        export_yolo_directory(temp, task_data, "yolo_ultralytics_detection", add_path_prefix=False)
        root = Path(temp)
        config = yaml.safe_load((root / "data.yaml").read_text())
        classes = [config["names"][i] for i in range(len(config["names"]))]
        converter_split = task.subset if task.subset not in {"", "default"} else "train"
        split_file = root / f"{converter_split}.txt"
        converted = set(split_file.read_text().splitlines()) if split_file.exists() else set()
        frames = []
        for image in images:
            index = task_data.rel_frame_id(image.frame)
            if index not in included and index not in deleted:
                continue
            key = client.object_key(image.path)
            rows = physical = checksum = ""
            deletion = 0
            if index in deleted:
                deletion = data.deletion_generations.get(str(index), 1)
            else:
                converted_image = f"images/{converter_split}/{image.path}"
                if converted_image not in converted:
                    raise PublicationError(f"YOLO conversion omitted image {image.path!r}")
                label = (root / "labels" / converter_split / image.path).with_suffix(".txt")
                rows = label.read_text() if label.is_file() else ""
            stat = client.api.stat(source["commit"], key)
            physical = stat["physical_address"]
            checksum = stat["checksum"]
            if not deletion:
                validate_original(
                    physical, allowed_prefixes, [source_namespace, destination_namespace]
                )
            frames.append(
                Frame(
                    task.pk,
                    index,
                    source["endpoint_url"],
                    source["repository"],
                    key,
                    source["commit"],
                    image.path,
                    split,
                    physical,
                    checksum,
                    rows,
                    classes,
                    deletion,
                )
            )
        return frames


def validate_original(address, prefixes, namespaces):
    from urllib.parse import unquote, urlsplit

    uri = urlsplit(address)
    if uri.scheme != "s3" or not uri.netloc or uri.query or uri.fragment or uri.username:
        raise PublicationError("Image requires an immutable external S3 object")
    relative_path(unquote(uri.path.removeprefix("/")))
    if not any(address.startswith(p.rstrip("/") + "/") for p in prefixes if p):
        raise PublicationError("Image is outside the configured immutable originals prefixes")
    if any(address.startswith(ns.rstrip("/") + "/") for ns in namespaces):
        raise PublicationError("Managed lakeFS objects cannot serve as durable originals")
