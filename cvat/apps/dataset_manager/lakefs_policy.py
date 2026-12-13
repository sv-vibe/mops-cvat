# SPDX-License-Identifier: MIT
"""Plan plain-file changes and reconcile destination evidence without database or network access."""

from copy import deepcopy

import yaml

from cvat.apps.dataset_manager.lakefs_yolo import PublicationError

OPERATION_KEY = "cvat-publication-id"


def structure(state):
    splits = {"train": [], "val": []}
    for entry in state.get("entries", {}).values():
        members = splits.setdefault(entry["split"], [])
        if entry["present"]:
            members.append("./" + entry["image"])
    config = {"names": dict(enumerate(state.get("classes", [])))}
    files = {}
    for name, paths in splits.items():
        config[name] = name + ".txt"
        files[name + ".txt"] = "".join(path + "\n" for path in sorted(paths))
    files["data.yaml"] = yaml.safe_dump(config, allow_unicode=True, sort_keys=False)
    return files


def adoption_state(state, objects, raw_config):
    # Every existing image must have a proven source identity. A first export may
    # also introduce images and append classes to a compatible populated tree.
    candidate = deepcopy(state)
    for entry in candidate["entries"].values():
        entry["present"] = entry["present"] and entry["image"] in objects
    config = yaml.safe_load(raw_config or b"")
    if isinstance(config, dict) and isinstance(config.get("names"), (list, dict)):
        candidate["classes"] = candidate["classes"][: len(config["names"])]
    return candidate


def expected_splits(objects, state, raw_config):
    """Check media and class identity before using any path from a destination manifest."""
    images = {entry["image"]: entry for entry in state["entries"].values() if entry["present"]}
    actual_images = {p for p in objects if p.startswith("images/")}
    if actual_images != images.keys():
        raise PublicationError(
            f"External image membership changed: {sorted(actual_images ^ images.keys())}"
        )
    for path, entry in images.items():
        obj = objects[path]
        if obj["physical_address"] != entry["physical"] or obj["checksum"] != entry["checksum"]:
            raise PublicationError(f"External image identity changed at {path}")
    files = structure(state)
    expected = yaml.safe_load(files["data.yaml"])
    config = yaml.safe_load(raw_config or b"") or {}
    if not isinstance(config, dict):
        raise PublicationError("Invalid data.yaml in publication root")
    if config.get("path") == ".":
        # Datumaro archives explicitly use the current directory as their dataset root.
        del config["path"]
    if isinstance(config.get("names"), list):
        config["names"] = dict(enumerate(config["names"]))
    # A populated dataset may omit a split which has no images yet.
    for split in ("train", "val", "test"):
        if not files.get(split + ".txt") and split not in config:
            expected.pop(split, None)
    if config != expected:
        changes = {
            key: (expected.get(key), config.get(key))
            for key in expected.keys() | config.keys()
            if expected.get(key) != config.get(key)
        }
        raise PublicationError(
            f"External class IDs or split configuration changed in data.yaml: {changes}"
        )
    allowed = set(files) | images.keys() | {e["label"] for e in images.values()}
    if unexpected := objects.keys() - allowed:
        raise PublicationError(f"Unowned dataset paths: {sorted(unexpected)}")
    return {
        config[split]: files[config[split]] for split in ("train", "val", "test") if split in config
    }


def verify_split(path, content, expected):
    actual = [p.removeprefix("./") for p in (content or b"").decode().splitlines()]
    expected_paths = [p.removeprefix("./") for p in expected.splitlines()]
    if content is None or sorted(actual) != sorted(expected_paths):
        changed = sorted(set(actual) ^ set(expected_paths))
        raise PublicationError(
            f"External split membership changed at {path}: {changed or 'missing file or duplicate image'}"
        )


def planned_changes(objects, plan):
    """Return missing imports, owned deletions and candidate writes for byte comparison."""
    imports = {p: uri for p, uri in plan["imports"].items() if p not in objects}
    deletes = set(plan["removals"]) & objects.keys()
    writes = {}
    for path, value in (plan["labels"] | structure(plan["state"])).items():
        if path in plan["labels"] and not value:
            if path in objects:
                deletes.add(path)
        else:
            writes[path] = value
    return imports, deletes, writes


def confirmed_publication(history, operation_id, confirmation):
    """Consume first-parent history newest first, through the captured base.

    A root commit before the base invalidates recovery. A newer commit can copy
    merge metadata, so consume the full history and retain the oldest match.
    """
    confirmed = None
    for current, commit in history:
        metadata = commit.get("metadata") or {}
        if (
            metadata.get(OPERATION_KEY) == operation_id
            and metadata.get("cvat-confirmation") == confirmation
            and commit["parents"] == [metadata.get("cvat_expected_base")]
        ):
            confirmed = current
        if not commit["parents"]:
            raise PublicationError(
                "Publication base is no longer in destination first-parent history"
            )
    return confirmed
