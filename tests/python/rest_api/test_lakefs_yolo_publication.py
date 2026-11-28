# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from time import monotonic, sleep
from urllib.parse import quote
from uuid import uuid4
from zipfile import ZipFile

import pytest
import yaml
from botocore.exceptions import ClientError
from PIL import Image

from shared.fixtures.lakefs import wait_for_request
from shared.utils.config import (
    delete_method,
    get_method,
    make_api_client,
    make_sdk_client,
    patch_method,
    post_method,
    put_method,
)

from .utils import create_task, export_task_dataset

pytestmark = [pytest.mark.with_external_services, pytest.mark.timeout(180)]

FORMAT = "Ultralytics YOLO Detection 1.0"
ROOT = "exports/training"


def _task(user, source_id, keys, *, project=None):
    task_id, _ = create_task(
        user,
        {
            "name": "Reannotate source media",
            **({"project_id": project} if project else {"labels": [{"name": "car"}]}),
        },
        {
            "image_quality": 95,
            "cloud_storage_id": source_id,
            "server_files": list(keys),
            "use_cache": True,
        },
    )
    return task_id


def _boxes(user, task, frames, *, tags=()):
    label = get_method(user, "labels", task_id=task).json()["results"][0]["id"]
    data = {
        "version": 0,
        "tracks": [],
        "shapes": [
            {
                "type": "rectangle",
                "label_id": label,
                "frame": frame,
                "points": points,
                "attributes": [],
            }
            for frame, points in frames
        ],
        "tags": [{"label_id": label, "frame": frame, "attributes": []} for frame in tags],
    }
    result = put_method(user, f"tasks/{task}/annotations", data)
    assert result.ok, result.text


def _accept(user, task):
    jobs = get_method(user, "jobs", task_id=task).json()["results"]
    assert jobs
    for job in jobs:
        response = patch_method(
            user, f"jobs/{job['id']}", {"stage": "acceptance", "state": "completed"}
        )
        assert response.ok, response.text


def _publish(user, task, destination_id, *, token=None, status="finished", project=False):
    params = {
        "format": FORMAT,
        "save_images": True,
        "layout": "files",
        "location": "cloud_storage",
        "cloud_storage_id": destination_id,
        "publication_id": token or str(uuid4()),
    }
    with make_api_client(user) as api:
        resource = api.projects_api if project else api.tasks_api
        handle, response = resource.create_dataset_export(id=task, **params)
        assert response.status == 202, response.data
    result = wait_for_request(user, handle.rq_id)
    assert result["status"] == status, result
    return result


def _paths(key):
    return f"{ROOT}/images/train/{key}", f"{ROOT}/labels/train/{key[:-4]}.txt"


def _split(lake, ref="main", root=ROOT):
    return lake.read(lake.destination, root + "/train.txt", ref).decode().splitlines()


def _assert_absent(lake, key, ref="main"):
    with pytest.raises(ClientError) as error:
        lake.read(lake.destination, key, ref)
    assert error.value.response["ResponseMetadata"]["HTTPStatusCode"] == 404


def test_publication_preserves_external_edits_and_shares_originals(
    admin_user, lakefs_dataset, tmp_path
):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    first, second = lake.originals
    task = _task(user, source["id"], [first, second])
    _boxes(user, task, [(0, [1, 2, 15, 20]), (1, [5, 6, 20, 33])])
    baseline = lake.head(lake.destination)
    _publish(user, task, target, status="failed")
    assert lake.head(lake.destination) == baseline
    _accept(user, task)
    published = _publish(user, task, target)["publication_result"]
    assert published == {
        "outcome": "published",
        "commit_id": lake.head(lake.destination),
        "skipped_task_ids": [],
    }
    original_commit = published["commit_id"]
    assert sorted(line.removeprefix("./") for line in _split(lake)) == sorted(
        f"images/train/{path}" for path in lake.originals
    )
    classes = yaml.safe_load(lake.read(lake.destination, ROOT + "/data.yaml"))["names"]
    assert classes in (["car"], {0: "car"})

    for key, data in lake.originals.items():
        image, label = _paths(key)
        original = lake.stat(lake.source, key, source["resolved_commit"])
        output = lake.stat(lake.destination, image)
        assert original["physical_address"] == output["physical_address"] == lake.addresses[key]
        assert original["checksum"] == output["checksum"]
        assert Image.open(BytesIO(lake.read(lake.destination, image))).size == (64, 48)
        assert lake.read(lake.destination, image) == data
        class_id, *xywh = lake.read(lake.destination, label).split()
        assert class_id == b"0" and len(xywh) == 4
        assert all(0 <= float(v) <= 1 for v in xywh)

    image1, label1 = _paths(first)
    _, label2 = _paths(second)
    old_label = lake.read(lake.destination, label1)
    external = b"0 0.50 0.60 0.30 0.40\n"
    lake.put(lake.destination, label2, external)
    lake.commit(lake.destination, "Edit second label externally")
    another = _task(user, source["id"], [first])
    assert not get_method(user, f"tasks/{another}/annotations").json()["shapes"]
    _boxes(user, another, [(0, [2, 3, 30, 40])])
    _accept(user, another)
    token = str(uuid4())
    changed = _publish(user, another, target, token=token)
    assert old_label != lake.read(lake.destination, label1)
    assert old_label == lake.read(lake.destination, label1, original_commit)
    assert lake.read(lake.destination, label2) == external
    assert _split(lake) == _split(lake, original_commit)
    lake.put(lake.destination, label1, external)
    latest = lake.commit(lake.destination, "Edit first label after CVAT publication")
    replay = _publish(user, another, target, token=token)
    assert replay["id"] == changed["id"]
    assert replay["publication_result"] == changed["publication_result"]
    assert lake.head(lake.destination) == latest
    assert lake.read(lake.destination, label1) == external

    # A normal CVAT upload invokes the real Ultralytics reader on the published tree.
    archive = tmp_path / "dataset.zip"
    keys = ["data.yaml", "train.txt", "val.txt"]
    for key in lake.originals:
        keys.extend(path.removeprefix(ROOT + "/") for path in _paths(key))
    with ZipFile(archive, "w") as dataset_zip:
        for key in keys:
            dataset_zip.writestr(key, lake.read(lake.destination, f"{ROOT}/{key}"))
    with make_sdk_client(user) as sdk:
        sdk.tasks.retrieve(task).import_annotations(FORMAT, archive, status_check_period=0.1)
    shapes = get_method(user, f"tasks/{task}/annotations").json()["shapes"]
    assert sorted(shape["frame"] for shape in shapes) == [0, 1]
    for shape in shapes:
        assert shape["points"] == pytest.approx([22.4, 19.2, 41.6, 38.4], abs=0.1)
    assert lake.head(lake.destination) == latest
    local_zip = export_task_dataset(
        user, id=task, format=FORMAT, save_images=True, location="local"
    )
    with ZipFile(BytesIO(local_zip)) as contents:
        assert "data.yaml" in contents.namelist()
    export_task_dataset(
        user,
        id=task,
        format=FORMAT,
        save_images=True,
        location="cloud_storage",
        cloud_storage_id=target,
        filename="legacy.zip",
        download_result=False,
    )
    with ZipFile(BytesIO(lake.read(lake.destination, ROOT + "/legacy.zip"))) as contents:
        assert "data.yaml" in contents.namelist()
    assert lake.head(lake.destination) == latest
    assert delete_method(user, f"tasks/{task}").status_code == 204
    assert lake.read(lake.destination, image1) == lake.originals[first]


def test_blank_and_tag_only_frames_clear_labels_on_each_new_request(admin_user, lakefs_dataset):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    first, second = lake.originals
    image1, label1 = _paths(first)
    _, label2 = _paths(second)
    task = _task(user, source, [first, second])
    _accept(user, task)
    _boxes(user, task, [(0, [0, 0, 10, 10]), (1, [10, 10, 30, 30])], tags=[1])
    with_boxes = _publish(user, task, target)["publication_result"]["commit_id"]
    assert lake.read(lake.destination, label1, with_boxes)
    assert lake.read(lake.destination, label2, with_boxes)
    external = b"0 .5 .5 .2 .2\n"
    lake.put(lake.destination, label2, external)
    lake.commit(lake.destination, "Change second label")
    _boxes(user, task, [(1, [10, 10, 30, 30])], tags=[0, 1])
    token = str(uuid4())
    _publish(user, task, target, token=token)
    _assert_absent(lake, label1)
    assert lake.read(lake.destination, image1) == lake.originals[first]
    assert _split(lake) == _split(lake, with_boxes)
    assert get_method(user, f"tasks/{task}/annotations").json()["tags"]
    assert lake.read(lake.destination, label2) == external

    blank = _task(user, source, [first])
    _accept(user, blank)
    for fresh in (False, True):
        lake.put(lake.destination, label1, external)
        head = lake.commit(lake.destination, "Restore boxes")
        _publish(user, task, target, token=token)
        assert lake.head(lake.destination) == head
        _publish(user, blank if fresh else task, target)
        _assert_absent(lake, label1)


def test_deleted_frame_acknowledgement_is_per_generation_and_destination(
    admin_user, lakefs_dataset
):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    targets = [lake.attach(user, "publication", prefix=p)["id"] for p in (ROOT, "second")]
    first = next(iter(lake.originals))
    image, label = _paths(first)
    a, b = [_task(user, source, [first]) for _ in range(2)]
    for task in (a, b):
        _boxes(user, task, [(0, [1, 2, 20, 30])])
        _accept(user, task)
    commits = [_publish(user, a, target)["publication_result"]["commit_id"] for target in targets]

    # B has already published these boxes when A removes the shared image.
    _publish(user, b, targets[0])

    def mark(deleted):
        response = patch_method(
            user, f"tasks/{a}/data/meta", {"deleted_frames": [0] if deleted else []}
        )
        assert response.ok, response.text

    mark(True)
    token = str(uuid4())
    _publish(user, a, targets[0], token=token)
    _assert_absent(lake, image)
    _assert_absent(lake, label)
    assert not _split(lake)
    assert lake.read(lake.destination, image, commits[0]) == lake.read(lake.source, first)
    restored = _publish(user, b, targets[0])["publication_result"]["commit_id"]
    _publish(user, a, targets[0], token=token)
    _publish(user, a, targets[0])
    assert lake.head(lake.destination) == restored
    assert lake.read(lake.destination, image) == lake.originals[first]
    assert lake.read(lake.destination, label) and _split(lake)
    _publish(user, a, targets[1])
    _assert_absent(lake, image.replace(ROOT, "second", 1))
    assert not _split(lake, root="second")
    mark(False)
    mark(True)
    _publish(user, a, targets[0])
    _assert_absent(lake, image)
    _assert_absent(lake, label)
    assert not _split(lake)


@pytest.mark.parametrize("structural_path", ["data.yaml", "train.txt"])
def test_concurrent_change_to_cvat_structure_blocks_merge(
    admin_user, lakefs_dataset, structural_path
):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    first, second = lake.originals
    a, b = [_task(user, source, [key]) for key in (first, second)]
    for task in (a, b):
        _boxes(user, task, [(0, [1, 2, 20, 30])])
        _accept(user, task)
    base = _publish(user, a, target)["publication_result"]["commit_id"]
    token = uuid4()
    with ThreadPoolExecutor(max_workers=1) as pool:
        request = pool.submit(_publish, user, b, target, token=str(token), status="failed")
        # The private branch exists only after the worker validated the base and
        # determined its write set. The import is asynchronous on that branch.
        deadline = monotonic() + 45
        while monotonic() < deadline:
            branches = lake.api(
                "GET", f"/{lake.destination}/branches", params={"prefix": "cvat-" + token.hex}
            ).json()["results"]
            if branches:
                break
            assert not request.done(), "Publication finished before private import"
            sleep(0.02)
        assert branches
        if structural_path == "train.txt":
            content = b"./images/val/camera-a/001.jpg\n"
        else:
            config = yaml.safe_load(lake.read(lake.destination, ROOT + "/" + structural_path, base))
            config["names"][0] = "external"
            content = yaml.safe_dump(config).encode()
        lake.put(lake.destination, ROOT + "/" + structural_path, content)
        external_commit = lake.commit(lake.destination, "Concurrent external structural edit")
        failed = request.result()
    assert structural_path in failed["message"], failed
    assert lake.head(lake.destination) == external_commit
    _assert_absent(lake, _paths(second)[0])
    assert lake.read(lake.destination, ROOT + "/" + structural_path) == content


def test_dirty_destination_retry_keeps_worker_snapshot(admin_user, lakefs_dataset):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    key = next(iter(lake.originals))
    task = _task(user, source, [key])
    _boxes(user, task, [(0, [2, 4, 20, 30])])
    _accept(user, task)
    base = lake.head(lake.destination)
    lake.put(lake.destination, "external-note", b"draft")
    token = str(uuid4())
    failed = _publish(user, task, target, token=token, status="failed")
    assert "uncommitted" in failed["message"].lower(), failed
    assert lake.head(lake.destination) == base
    assert lake.read(lake.destination, "external-note") == b"draft"
    _assert_absent(lake, _paths(key)[0])
    lake.commit(lake.destination, "External writer commits its own edits")
    _boxes(user, task, [(0, [30, 20, 60, 45])])
    job = get_method(user, "jobs", task_id=task).json()["results"][0]
    changed = patch_method(
        user, f"jobs/{job['id']}", {"stage": "annotation", "state": "in progress"}
    )
    assert changed.ok, changed.text
    published = _publish(user, task, target, token=token)
    assert published["publication_result"]["outcome"] == "published"
    _, cx, cy, w, h = lake.read(lake.destination, _paths(key)[1]).split()
    assert [float(v) for v in (cx, cy, w, h)] == pytest.approx(
        [11 / 64, 17 / 48, 18 / 64, 26 / 48], abs=1e-5
    )
    assert lake.read(lake.destination, "external-note") == b"draft"


@pytest.mark.parametrize("overlap", [False, True], ids=["different-image", "same-image"])
def test_simultaneous_requests_keep_both_versions(admin_user, lakefs_dataset, overlap):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    first, second = lake.originals
    keys = [first, first if overlap else second]
    tasks = [_task(user, source, [key]) for key in keys]
    for task, box in zip(tasks, ([0, 0, 20, 20], [10, 10, 50, 30])):
        _boxes(user, task, [(0, box)])
        _accept(user, task)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda task: _publish(user, task, target), tasks))
    commits = [r["publication_result"]["commit_id"] for r in results]
    assert len(set(commits)) == 2 and lake.head(lake.destination) in commits
    labels = [
        lake.read(lake.destination, _paths(key)[1], commit) for key, commit in zip(keys, commits)
    ]
    assert labels[0] != labels[1]
    assert len(_split(lake)) == len(set(keys))
    if overlap:
        assert (
            lake.read(lake.destination, _paths(first)[1])
            == labels[commits.index(lake.head(lake.destination))]
        )
    else:
        assert [lake.read(lake.destination, _paths(key)[1]) for key in keys] == labels


def test_project_reports_eight_eligible_two_skipped_and_preserves_baselines(
    admin_user, lakefs_dataset
):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    first, second = lake.originals
    result = post_method(
        user, "projects", {"name": "Partial acceptance", "labels": [{"name": "car"}]}
    )
    assert result.status_code == 201, result.text
    project = result.json()["id"]
    eligible = [_task(user, source, [first], project=project) for _ in range(8)]
    skipped = [_task(user, source, [second], project=project) for _ in range(2)]

    def reopen(task):
        job = get_method(user, "jobs", task_id=task).json()["results"][0]
        result = patch_method(
            user, f"jobs/{job['id']}", {"stage": "annotation", "state": "in progress"}
        )
        assert result.ok, result.text

    _accept(user, skipped[0])
    _boxes(user, skipped[0], [(0, [0, 0, 20, 30])])
    previous = _publish(user, skipped[0], target)["publication_result"]["commit_id"]
    reopen(skipped[0])
    _boxes(user, skipped[0], [(0, [10, 20, 40, 45])])
    for task in eligible:
        _accept(user, task)
        _boxes(user, task, [(0, [2, 8, 20, 36])])
    token = str(uuid4())
    partial = _publish(user, project, target, project=True, token=token)["publication_result"]
    assert partial["outcome"] == "published" and sorted(partial["skipped_task_ids"]) == sorted(
        skipped
    )
    assert previous != partial["commit_id"] == lake.head(lake.destination)
    assert len(_split(lake)) == 2
    label = _paths(second)[1]
    assert lake.read(lake.destination, label) == lake.read(lake.destination, label, previous)
    for task in eligible:
        reopen(task)
    none = _publish(user, project, target, project=True)["publication_result"]
    assert none["outcome"] == "nothing_eligible"
    assert sorted(none["skipped_task_ids"]) == sorted(eligible + skipped)
    assert lake.head(lake.destination) == partial["commit_id"]
    assert (
        _publish(user, project, target, project=True, token=token)["publication_result"] == partial
    )
    _accept(user, skipped[0])
    _publish(user, skipped[0], target)
    assert lake.read(lake.destination, label) != lake.read(lake.destination, label, previous)


def test_failed_image_import_keeps_published_tree_and_resumes(admin_user, lakefs_dataset):
    from urllib.parse import urlsplit

    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    first, second = lake.originals
    a, b = [_task(user, source, [key]) for key in (first, second)]
    for task in (a, b):
        _accept(user, task)
        _boxes(user, task, [(0, [2, 4, 20, 30])])
    published = _publish(user, a, target)["publication_result"]["commit_id"]
    # Force the exact object import to fail after the worker reads its pinned stat.
    original = urlsplit(lake.addresses[second])
    obj = {"Bucket": original.netloc, "Key": original.path.lstrip("/")}
    lake.minio.delete_object(**obj)
    token = str(uuid4())
    failed = _publish(user, b, target, token=token, status="failed")
    assert lake.head(lake.destination) == published
    assert lake.read(lake.destination, _paths(first)[1], published)
    _assert_absent(lake, _paths(second)[0])
    assert second not in "\n".join(_split(lake))
    assert failed["message"]
    lake.minio.put_object(**obj, Body=lake.originals[second], ContentType="image/jpeg")
    _publish(user, b, target, token=token)
    assert lake.read(lake.destination, _paths(second)[0]) == lake.originals[second]


def test_suffix_and_collision_use_real_frame_paths(admin_user, lakefs_dataset, request):
    from urllib.parse import urlsplit

    lake, user = lakefs_dataset, admin_user
    first, second = lake.originals
    suffixed = "camera-a/001_1.jpg"
    collision = "camera-a/001.png"
    new_image = BytesIO()
    Image.new("RGB", (64, 48), "green").save(new_image, format="PNG")
    parent = urlsplit(lake.addresses[first])
    png_key = parent.path.lstrip("/").rsplit("/", 1)[0] + "/001.png"
    obj = {"Bucket": parent.netloc, "Key": png_key}
    lake.minio.put_object(**obj, Body=new_image.getvalue(), ContentType="image/png")
    request.addfinalizer(lambda: lake.minio.delete_object(**obj))
    lake.import_images(
        lake.source,
        [
            {"type": "object", "path": lake.addresses[second], "destination": suffixed},
            {"type": "object", "path": f"s3://{parent.netloc}/{png_key}", "destination": collision},
        ],
    )
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    valid = _task(user, source, [first, suffixed, second])
    _accept(user, valid)
    _boxes(user, valid, [(0, [2, 2, 8, 8]), (1, [4, 4, 16, 16]), (2, [8, 8, 32, 32])])
    head = _publish(user, valid, target)["publication_result"]["commit_id"]
    assert set(v.removeprefix("./") for v in _split(lake)) == {
        f"images/train/{key}" for key in (first, suffixed, second)
    }
    assert (
        len({lake.read(lake.destination, _paths(key)[1]) for key in (first, suffixed, second)}) == 3
    )
    bad = _task(user, source, [collision])
    _accept(user, bad)
    failed = _publish(user, bad, target, status="failed")
    assert "collision" in failed["message"].lower()
    assert lake.head(lake.destination) == head


def test_default_target_validates_options_and_binds_token(admin_user, lakefs_dataset):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication")["id"]
    key = next(iter(lake.originals))
    task, _ = create_task(
        user,
        {
            "name": "Default target",
            "labels": [{"name": "car"}],
            "target_storage": {"location": "cloud_storage", "cloud_storage_id": target},
        },
        {"image_quality": 95, "server_files": [key], "cloud_storage_id": source, "use_cache": True},
    )
    _accept(user, task)
    params = {
        "layout": "files",
        "format": FORMAT,
        "save_images": "true",
        "publication_id": str(uuid4()),
    }
    url = f"tasks/{task}/dataset/export"
    head = lake.head(lake.destination)
    for change in (
        {"filename": "archive.zip"},
        {"save_images": "false"},
        {"format": "COCO 1.0"},
        {"publication_id": "invalid"},
        {"location": "local"},
        {"cloud_storage_id": source, "location": "cloud_storage"},
    ):
        response = post_method(user, url, None, **(params | change))
        assert response.status_code == 400, (change, response.text)
    assert lake.head(lake.destination) == head
    result = post_method(user, url, None, **params)
    assert result.status_code == 202, result.text
    handle = result.json()["rq_id"]
    cancellation = post_method(user, f"requests/{quote(handle, safe='')}/cancel", None)
    assert cancellation.status_code == 400
    assert "publication" in cancellation.text
    completed = wait_for_request(user, handle)
    assert completed["status"] == "finished", completed
    assert completed["operation"]["publication_id"] == params["publication_id"]
    assert lake.read(lake.destination, "images/train/" + key) == lake.originals[key]
    _boxes(user, task, [(0, [2, 3, 18, 25])])
    _publish(user, task, target)
    assert lake.read(lake.destination, "labels/train/" + key[:-4] + ".txt")
    another = _task(user, source, [key])
    conflict = post_method(
        user,
        f"tasks/{another}/dataset/export",
        None,
        **(params | {"location": "cloud_storage", "cloud_storage_id": target}),
    )
    assert conflict.status_code == 400, conflict.text
    assert "bound" in conflict.text


@pytest.mark.parametrize("mode", ["gt_pool", "consensus"])
def test_contributors_and_validation_placeholders(admin_user, lakefs_dataset, mode):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    first, second = lake.originals
    spec = {"name": "Contributing jobs", "labels": [{"name": "car"}]}
    data = {
        "image_quality": 95,
        "use_cache": True,
        "server_files": [first, second],
        "cloud_storage_id": source,
    }
    if mode == "consensus":
        spec["consensus_replicas"] = 2
    else:
        spec["segment_size"] = 1
        data.update(
            sorting_method="random",
            validation_params={
                "mode": mode,
                "frame_selection_method": "manual",
                "frames_per_job_count": 1,
                "frames": [second],
            },
        )
    task, _ = create_task(user, spec, data)
    jobs = get_method(user, "jobs", task_id=task).json()["results"]
    contributing = next(j for j in jobs if j["type"] == "annotation")
    response = patch_method(
        user, f"jobs/{contributing['id']}", {"stage": "acceptance", "state": "completed"}
    )
    assert response.ok, response.text
    if mode == "consensus":
        replicas = [j for j in jobs if j["type"] == "consensus_replica"]
        assert replicas and all(j["state"] == "new" for j in replicas)
        _publish(user, task, target)
        assert len(_split(lake)) == 2
        return

    gt = next(j for j in jobs if j["type"] == "ground_truth")
    base = lake.head(lake.destination)
    failed = _publish(user, task, target, status="failed")
    assert "acceptance" in failed["message"]
    assert lake.head(lake.destination) == base
    _boxes(user, task, [(gt["start_frame"], [1, 2, 20, 30])])
    _accept(user, task)
    _publish(user, task, target)
    assert len(_split(lake)) == 2
    external = b"0 0.1 0.2 0.3 0.4\n"
    image, label = _paths(second)
    lake.put(lake.destination, label, external)
    head = lake.commit(lake.destination, "Edit the real GT image's label")
    layout = get_method(user, f"tasks/{task}/validation_layout").json()
    placeholder = layout["honeypot_frames"][0]
    assert placeholder != gt["start_frame"]
    response = patch_method(
        user, f"jobs/{contributing['id']}/data/meta", {"deleted_frames": [placeholder]}
    )
    assert response.ok, response.text
    _publish(user, task, target)
    assert lake.head(lake.destination) == head
    assert lake.read(lake.destination, label) == external
    assert lake.read(lake.destination, image) == lake.originals[second]
    assert len(_split(lake)) == 2


@pytest.mark.parametrize("compatible", [True, False])
def test_existing_dataset_is_checked_before_adoption(admin_user, lakefs_dataset, compatible):
    lake, user = lakefs_dataset, admin_user
    source = lake.attach(user, "source")["id"]
    target = lake.attach(user, "publication", prefix=ROOT)["id"]
    key = next(iter(lake.originals))
    image, label = _paths(key)
    lake.import_images(
        lake.destination, [{"type": "object", "path": lake.addresses[key], "destination": image}]
    )
    lake.put(lake.destination, ROOT + "/train.txt", f"./images/train/{key}\n")
    lake.put(
        lake.destination,
        ROOT + "/data.yaml",
        yaml.safe_dump(
            {"path": ".", "train": "train.txt", "names": {0: "car" if compatible else "pedestrian"}}
        ),
    )
    external = b"0 .5 .5 .3 .3\n"
    lake.put(lake.destination, label, external)
    head = lake.commit(lake.destination, "Initialize external dataset")
    task = _task(user, source, [key])
    _accept(user, task)
    _boxes(user, task, [(0, [0, 0, 10, 10])])
    if compatible:
        _publish(user, task, target)
        assert lake.head(lake.destination) != head
        assert lake.read(lake.destination, label) != external
        assert lake.read(lake.destination, label, head) == external
        assert lake.stat(lake.destination, image)["physical_address"] == lake.addresses[key]
    else:
        failed = _publish(user, task, target, status="failed")
        assert "data.yaml" in failed["message"]
        assert lake.head(lake.destination) == head
        assert lake.read(lake.destination, label) == external
