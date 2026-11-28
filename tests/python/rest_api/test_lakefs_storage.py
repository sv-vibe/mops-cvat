# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

from io import BytesIO
from urllib.parse import quote, urlencode

import pytest
from PIL import Image

from shared.fixtures.lakefs import wait_for_request
from shared.utils.config import get_method, make_sdk_client, patch_method, post_method

from .utils import create_task

pytestmark = [pytest.mark.with_external_services, pytest.mark.timeout(180)]


@pytest.mark.parametrize("use_manifest", [False, True], ids=["list", "manifest"])
def test_task_uses_selected_commit_after_branch_advances(admin_user, lakefs_dataset, use_manifest):
    lake = lakefs_dataset
    first, second = lake.originals
    pinned = lake.head(lake.source)
    lake.put(lake.source, first, lake.originals[second])
    lake.put(lake.source, "staged-only.jpg", lake.originals[second])
    manifests = ["manifest.jsonl"] if use_manifest else []
    storage = lake.attach(admin_user, "source", manifests=manifests)
    assert storage["resolved_commit"] == pinned
    url = f"cloudstorages/{storage['id']}"
    params = {"page_size": 1}
    if use_manifest:
        params["manifest_path"] = manifests[0]
    names = []
    while True:
        response = get_method(admin_user, url + "/content-v2", **params)
        assert response.status_code == 200, response.text
        page = response.json()
        names.extend(entry["name"] for entry in page["content"])
        if not page["next"]:
            break
        assert page["next"] != params.get("next_token")
        params["next_token"] = quote(page["next"], safe="")
    assert {"camera-a", "camera-b"} <= set(names)
    assert "staged-only.jpg" not in names

    # Move the source before either worker opens the file or its manifest.
    lake.commit(lake.source, "Advance source after attachment")
    if use_manifest:
        preview = get_method(admin_user, url + "/preview")
        assert preview.ok, preview.text
        red, _, blue = Image.open(BytesIO(preview.content)).convert("RGB").getpixel((10, 10))
        assert red > blue

    task, _ = create_task(
        admin_user,
        {"name": "Pinned media", "labels": [{"name": "box"}]},
        {
            "cloud_storage_id": storage["id"],
            "server_files": [*manifests, first],
            "use_cache": True,
            "image_quality": 100,
        },
    )
    response = get_method(
        admin_user, f"tasks/{task}/data", type="frame", quality="original", number=0
    )
    assert response.ok, response.text
    assert response.content == lake.originals[first]

    task = post_method(admin_user, "tasks", {"name": "Staged media", "labels": [{"name": "box"}]})
    assert task.status_code == 201, task.text
    rejected = post_method(
        admin_user,
        f"tasks/{task.json()['id']}/data",
        {
            "cloud_storage_id": storage["id"],
            "server_files": ["staged-only.jpg"],
            "use_cache": True,
            "image_quality": 100,
        },
    )
    if rejected.status_code == 202:
        rejected = wait_for_request(admin_user, rejected.json()["rq_id"])
        assert rejected["status"] == "failed", rejected
    else:
        assert rejected.status_code == 400, rejected.text

    new_attributes = urlencode(
        {"endpoint_url": lake.container_endpoint, "role": "source", "ref": lake.head(lake.source)}
    )
    changed = patch_method(admin_user, url, {"specific_attributes": new_attributes})
    assert changed.status_code == 400, changed.text
    assert get_method(admin_user, url).json()["resolved_commit"] == pinned
    assert lake.attach(admin_user, "source")["resolved_commit"] == lake.head(lake.source)


@pytest.mark.parametrize("lightweight", [False, True], ids=["full", "lightweight"])
def test_task_backup_uses_pinned_media(admin_user, lakefs_dataset, tmp_path, lightweight):
    lake = lakefs_dataset
    first, second = lake.originals
    source = lake.attach(admin_user, "source")
    task_id, _ = create_task(
        admin_user,
        {"name": "Snapshot backup", "labels": [{"name": "box"}]},
        {
            "cloud_storage_id": source["id"],
            "server_files": [first],
            "use_cache": True,
            "image_quality": 100,
        },
    )
    lake.put(lake.source, first, lake.originals[second])
    lake.commit(lake.source, "Replace an image after task creation")

    with make_sdk_client(admin_user) as client:
        backup = tmp_path / "task.zip"
        client.tasks.retrieve(task_id).download_backup(backup, lightweight=lightweight)
        restored = client.tasks.create_from_backup(backup)
    if lightweight:
        newer = lake.attach(admin_user, "source")
        url = f"tasks/{restored.id}/data/meta"
        wrong = patch_method(admin_user, url, {"cloud_storage_id": newer["id"]})
        assert wrong.status_code == 400, wrong.text
        correct = patch_method(admin_user, url, {"cloud_storage_id": source["id"]})
        assert correct.ok, correct.text

    frame = get_method(
        admin_user, f"tasks/{restored.id}/data", type="frame", quality="original", number=0
    )
    assert frame.ok, frame.text
    assert frame.content == lake.originals[first]
