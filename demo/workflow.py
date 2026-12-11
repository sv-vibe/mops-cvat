"""Resumable demo client. Runs in the fork server image on the Compose network."""

import fcntl
import json
import os
import sys
import time
import uuid
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, urlencode
from zipfile import ZipFile

import boto3
import requests
from botocore.config import Config
from botocore.exceptions import ClientError
from PIL import Image, ImageDraw

FORMAT = "Ultralytics YOLO Detection 1.0"
SOURCE, DEST = "working", "training"
PATHS = ("yard/truck.jpg", "dock/boat.jpg")
BOXES = {PATHS[0]: [150, 150, 460, 295], PATHS[1]: [95, 74, 430, 308]}
FILE = Path("/state/workflow.json")
RECEIPT = Path("/state/auto-publication.json")
CVAT = "http://cvat-server:8080/api"
LAKE = "http://lakefs:8000/api/v1/repositories"
AUTH = ("presenter", os.environ["CVAT_PASSWORD"])
state = {}


def save(**changes):
    state.update(changes)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(FILE)


def request(method, url, *, missing=False, **kwargs):
    auth = AUTH if url.startswith(CVAT + "/") else (os.environ["LAKEFS_KEY"], os.environ["LAKEFS_PASSWORD"])
    res = requests.request(method, url, auth=auth, timeout=60, **kwargs)
    if missing and res.status_code == 404:
        return None
    if not res.ok:
        detail = res.text[:1200]
        for key in ("LAKEFS_KEY", "LAKEFS_PASSWORD", "CVAT_PASSWORD", "MINIO_PASSWORD"):
            if value := os.environ.get(key):
                detail = detail.replace(value, "***")
        raise RuntimeError(f"{method} {res.request.path_url}: HTTP {res.status_code}: {detail}")
    return res


def cv(method, path, **kwargs):
    return request(method, f"{CVAT}/{path}", **kwargs).json()


def list_cv(path, **params):
    url = f"{CVAT}/{path}"
    while url:
        page = request("GET", url, params=params).json()
        yield from page["results"]
        url, params = page["next"], {}


def lake(method, path, **kwargs):
    return request(method, LAKE + path, **kwargs)


def head(repo):
    return lake("GET", f"/{repo}/branches/main").json()["commit_id"]


def object_bytes(repo, ref, path):
    return lake("GET", f"/{repo}/refs/{ref}/objects", params={"path": path}).content


def stat(repo, ref, key, *, missing=False):
    result = lake("GET", f"/{repo}/refs/{ref}/objects/stat", params={"path": key}, missing=missing)
    return result.json() if result is not None else None


def wait_for(get, finished, description):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        result = get()
        if result.get("error") or result.get("status") == "failed":
            raise RuntimeError(f"{description}: {result.get('error') or result.get('message')}")
        if finished(result):
            return result
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for {description}")


def wait_cvat(rq):
    return wait_for(lambda: cv("GET", "requests/" + quote(rq, safe="")), lambda r: r["status"] == "finished", rq)


def picture(key):
    image = Image.new("RGB", (600, 375), "#d8e9eb")
    d = ImageDraw.Draw(image)
    if key == PATHS[0]:
        d.rectangle((0, 252, 600, 375), fill="#757e81")
        for x in range(15, 600, 115):
            d.rectangle((x, 331, x + 55, 336), fill="#eee7c2")
        d.rounded_rectangle((108, 145, 348, 252), 6, fill="#d56a32")
        for x in range(123, 348, 24):
            d.line((x, 154, x, 240), fill="#ea9968", width=3)
        d.polygon([(351, 181), (418, 181), (465, 226), (465, 261), (351, 261)], fill="#24596d")
        d.polygon([(368, 188), (414, 188), (443, 216), (368, 216)], fill="#b3dce0")
        d.rectangle((110, 248, 460, 263), fill="#30404a")
        for x in (165, 398):
            d.ellipse((x - 23, 238, x + 23, 284), fill="#27353d")
            d.ellipse((x - 10, 251, x + 10, 271), fill="#aabbae")
    else:
        d.rectangle((0, 245, 600, 375), fill="#558a9a")
        d.polygon([(111, 245), (432, 245), (365, 303), (160, 303)], fill="#a34c39")
        d.line((269, 75, 269, 247), fill="#35434a", width=7)
        d.polygon([(259, 86), (259, 230), (133, 230)], fill="#fbf9e9")
        d.polygon([(280, 107), (280, 230), (389, 230)], fill="#e7b452")
    out = BytesIO()
    image.save(out, format="JPEG", quality=92)
    return out.getvalue()


def minio():
    return boto3.client(
        "s3",
        endpoint_url="http://minio:9000",
        region_name="us-east-1",
        aws_access_key_id="stand-minio",
        aws_secret_access_key=os.environ["MINIO_PASSWORD"],
        config=Config(s3={"addressing_style": "path"}),
    )


def address(key):
    return "s3://originals/immutable/" + key


def seed_storage():
    s3 = minio()
    for bucket in ("originals", "managed"):
        if bucket not in [b["Name"] for b in s3.list_buckets()["Buckets"]]:
            s3.create_bucket(Bucket=bucket)
    for repo in (SOURCE, DEST):
        namespace = f"s3://managed/{repo}"
        existing = lake("GET", "/" + repo, missing=True)
        if existing is None:
            lake("POST", "", json={"name": repo, "storage_namespace": namespace, "default_branch": "main"})
        elif existing.json()["storage_namespace"].rstrip("/") != namespace:
            raise RuntimeError(f"Unexpected namespace for {repo}")
    for key in PATHS:
        obj = {"Bucket": "originals", "Key": "immutable/" + key}
        data = picture(key)
        try:
            previous = s3.get_object(**obj)["Body"].read()
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "NoSuchKey":
                raise
            s3.put_object(**obj, Body=data, ContentType="image/jpeg", IfNoneMatch="*")
        else:
            if previous != data:
                raise RuntimeError(f"Original differs: {key}")
    ref = state.get("source_commit") or head(SOURCE)
    absent = [k for k in PATHS if stat(SOURCE, ref, k, missing=True) is None]
    if absent:
        endpoint = f"/{SOURCE}/branches/main/import"
        job = state.get("lake_import")
        if job:
            status = lake("GET", endpoint, params={"id": job}, missing=True)
            if status is None or status.json().get("error"):
                job = None
        if not job:
            paths = [{"type": "object", "path": address(k), "destination": k} for k in absent]
            job = lake(
                "POST", endpoint, json={"paths": paths, "commit": {"message": "Reference demo originals"}}
            ).json()["id"]
            save(lake_import=job)
        result = wait_for(lambda: lake("GET", endpoint, params={"id": job}).json(), lambda r: r["completed"], job)
        ref = result["commit"]["id"]
    for key in PATHS:
        assert stat(SOURCE, ref, key)["physical_address"] == address(key), key
    save(source_commit=ref)


def ensure_row(endpoint, field, name, body):
    matches = [r for r in list_cv(endpoint) if r[field] == name]
    if len(matches) > 1:
        raise RuntimeError(f"Ambiguous demo identity: {endpoint}/{name}")
    return matches[0] if matches else cv("POST", endpoint, json={field: name, **body})


def attach(role, repo):
    source = role == "source"
    attrs = {"endpoint_url": "http://lakefs:8000", "role": role, "ref": state["source_commit"] if source else "main"}
    row = ensure_row(
        "cloudstorages",
        "display_name",
        repo,
        {
            "provider_type": "LAKEFS",
            "resource": repo,
            "credentials_type": "KEY_SECRET_KEY_PAIR",
            "key": os.environ["LAKEFS_KEY"],
            "secret_key": os.environ["LAKEFS_PASSWORD"],
            "specific_attributes": urlencode(attrs),
        },
    )
    assert row["resource"] == repo and (not source or row["resolved_commit"] == state["source_commit"])
    return row["id"]


def prepare_task(name, keys, project, target, source):
    task = ensure_row(
        "tasks",
        "name",
        name,
        {
            "project_id": project,
            "subset": "train",
            "target_storage": {"location": "cloud_storage", "cloud_storage_id": target},
        },
    )
    tid = task["id"]
    assert task["project_id"] == project
    if not task.get("size"):
        key = f"data_{tid}"
        rq = state.get(key)
        if rq:
            previous = request("GET", f"{CVAT}/requests/{quote(rq, safe='')}", missing=True)
            if previous is None or previous.json()["status"] == "failed":
                rq = None
        if not rq:
            jobs = [
                r
                for r in list_cv("requests")
                if r["operation"].get("task_id") == tid and r["operation"]["type"] == "create:task"
            ]
            if jobs and jobs[0]["status"] != "failed":
                rq = jobs[0]["id"]
            else:
                rq = cv(
                    "POST",
                    f"tasks/{tid}/data",
                    json={
                        "server_files": list(keys),
                        "cloud_storage_id": source,
                        "image_quality": 95,
                        "use_cache": True,
                    },
                )["rq_id"]
            save(**{key: rq})
        wait_cvat(rq)
    frames = [f["name"] for f in cv("GET", f"tasks/{tid}/data/meta")["frames"]]
    assert sorted(frames) == sorted(keys), frames
    (job,) = list(list_cv("jobs", task_id=tid))
    return tid, job["id"], frames


def annotations(tid):
    return cv("GET", f"tasks/{tid}/annotations")["shapes"]


def label(key):
    return "labels/train/" + key.rsplit(".", 1)[0] + ".txt"


def publish(task, target, token):
    return cv(
        "POST",
        f"tasks/{task}/dataset/export",
        params={
            "layout": "files",
            "format": FORMAT,
            "save_images": "true",
            "location": "cloud_storage",
            "cloud_storage_id": target,
            "publication_id": token,
        },
    )["rq_id"]


def accepted(job):
    current = cv("GET", f"jobs/{job}")
    return current["stage"] == "acceptance" and current["state"] == "completed"


def read_receipt():
    return json.loads(RECEIPT.read_text()) if RECEIPT.exists() else {}


def save_receipt(receipt):
    temporary = RECEIPT.with_suffix(".tmp")
    temporary.write_text(json.dumps(receipt))
    temporary.replace(RECEIPT)


def auto_export():
    receipt = read_receipt()
    while True:
        config = json.loads(FILE.read_text()) if FILE.exists() else {}
        if assignment := config.get("auto_token"):
            ready = accepted(config["job"])
            if receipt.get("assignment") != assignment or (receipt.get("commit") and not ready):
                # Record the cycle before POST so a lost response or restart uses the same UUID.
                receipt = {"assignment": assignment, "token": str(uuid.uuid4())}
                save_receipt(receipt)
                print(f"Watching job {config['job']} for completed acceptance", flush=True)
            if ready and "commit" not in receipt:
                rq = publish(config["prepared"], config["target"], receipt["token"])
                print(f"Accepted job {config['job']}, submitted export {rq}", flush=True)
                result = wait_cvat(rq)["publication_result"]
                if result["outcome"] not in {"published", "unchanged"}:
                    raise RuntimeError(f"Automatic export ended with {result['outcome']}")
                receipt.update(request=rq, commit=result["commit_id"], outcome=result["outcome"])
                save_receipt(receipt)
                print(f"Export {result['outcome']}: {result['commit_id']}", flush=True)
        time.sleep(2)


def arm_auto_export(task, job, target):
    if "auto_token" in state:
        return
    already_accepted = accepted(job)
    if already_accepted and head(DEST) != state["baseline"]:
        # An older stand may already have published this job manually.
        return
    shapes = annotations(task)
    if not already_accepted and len(shapes) == 1 and shapes[0]["points"] == BOXES[PATHS[0]]:
        shape = shapes[0]
        shape["points"] = [108, 145, 465, 285]
        cv("PATCH", f"jobs/{job}/annotations", params={"action": "update"}, json={"shapes": [shape]})
    save(auto_token=str(uuid.uuid4()), target=target)


def fill():
    seed_storage()
    source, target = attach("source", SOURCE), attach("publication", DEST)
    project = ensure_row("projects", "name", "Harbor inspection", {"labels": [{"name": "vehicle"}]})["id"]
    tid, jid, frames = prepare_task("Harbor baseline", PATHS, project, target, source)
    if not state.get("baseline"):
        if not annotations(tid):
            lid = next(list_cv("labels", project_id=project))["id"]
            shapes = [
                {"type": "rectangle", "label_id": lid, "frame": i, "points": BOXES[k], "attributes": []}
                for i, k in enumerate(frames)
            ]
            cv("PUT", f"tasks/{tid}/annotations", json={"version": 0, "tracks": [], "tags": [], "shapes": shapes})
        cv("PATCH", f"jobs/{jid}", json={"stage": "acceptance", "state": "completed"})
        if "baseline_token" not in state:
            save(baseline_token=str(uuid.uuid4()))
        rq = publish(tid, target, state["baseline_token"])
        result = wait_cvat(rq)["publication_result"]
        assert result["outcome"] == "published" and result["commit_id"] == head(DEST), result
        save(baseline=result["commit_id"], baseline_request=rq)
    base = state["baseline"]
    lake("GET", f"/{DEST}/commits/{base}")
    key = PATHS[0]
    edit, job, _ = prepare_task("Harbor reannotation", [key], project, target, source)
    if state.get("prepared") != edit:
        if not annotations(edit):
            # Reconcile a submitted import even if the client died before saving its handle.
            imports = [
                r
                for r in list_cv("requests")
                if r["operation"].get("task_id") == edit
                and r["operation"]["type"] == "import:annotations"
                and r["status"] != "failed"
            ]
            if imports:
                rq = imports[0]["id"]
            else:
                archive = BytesIO()
                with ZipFile(archive, "w") as z:
                    for path in ("data.yaml", label(key), "images/train/" + key):
                        z.writestr(path, object_bytes(DEST, base, path))
                    z.writestr("train.txt", f"./images/train/{key}\n")
                    z.writestr("val.txt", "")
                rq = cv(
                    "POST",
                    f"tasks/{edit}/annotations",
                    params={"format": FORMAT, "location": "local"},
                    files={"annotation_file": ("annotation.zip", archive.getvalue(), "application/zip")},
                )["rq_id"]
            wait_cvat(rq)
        assert len(annotations(edit)) == 1, "Expected one imported rectangle"
        save(prepared=edit, job=job)
    arm_auto_export(edit, job, target)
    print(f"Job: http://localhost:{os.environ['CVAT_PORT']}/tasks/{edit}/jobs/{job}")
    print(f"Acceptance: http://localhost:{os.environ['CVAT_PORT']}/tasks/{edit}")
    root = f"http://localhost:{os.environ['LAKEFS_PORT']}/repositories/{DEST}"
    print(f"Baseline: {root}/commits/{base}\nDestination: {root}/objects?ref=main")


def verify():
    base, edit = state["baseline"], state["prepared"]
    assignment = state.get("auto_token")
    if assignment:
        if not accepted(state["job"]):
            raise RuntimeError("Save the rectangle and set the job to acceptance / completed")
        receipt = wait_for(
            read_receipt,
            lambda r: r.get("assignment") == assignment and r.get("commit"),
            "automatic export (stand.sh logs auto-export)",
        )
    final = head(DEST)
    if assignment:
        assert final == receipt["commit"], "The automatic publication is not the destination head"
    assert final != base, "Publish the edited job first"
    matches = [
        r
        for r in list_cv("requests")
        if r["operation"].get("task_id") == edit
        and r["status"] == "finished"
        and (r.get("publication_result") or {}).get("commit_id") == final
        and (not assignment or (r["id"] == receipt["request"] and r["operation"]["publication_id"] == receipt["token"]))
    ]
    assert matches, "No finished reannotation export matches the destination head"
    for ref, token in ((base, state["baseline_token"]), (final, matches[0]["operation"]["publication_id"])):
        commit = lake("GET", f"/{DEST}/commits/{ref}").json()
        assert commit["id"] == ref and commit["metadata"]["cvat-publication-id"] == token, ref
    changed_label = label(PATHS[0])
    changes = lake("GET", f"/{DEST}/refs/{base}/diff/{final}", params={"delimiter": "", "type": "two_dot"}).json()
    assert not changes["pagination"]["has_more"] and [r["path"] for r in changes["results"]] == [changed_label], changes
    for path in ("train.txt", "val.txt", "data.yaml", label(PATHS[1])):
        assert object_bytes(DEST, base, path) == object_bytes(DEST, final, path), path
    split = object_bytes(DEST, final, "train.txt").decode().splitlines()
    assert sorted(x.removeprefix("./") for x in split) == sorted("images/train/" + k for k in PATHS)
    for key in PATHS:
        original = minio().get_object(Bucket="originals", Key="immutable/" + key)["Body"].read()
        for repo, ref, path in [(SOURCE, state["source_commit"], key)] + [
            (DEST, r, "images/train/" + key) for r in (base, final)
        ]:
            assert stat(repo, ref, path)["physical_address"] == address(key), (repo, ref, path)
            assert object_bytes(repo, ref, path) == original, path
    before, after = [object_bytes(DEST, r, changed_label).decode().strip() for r in (base, final)]
    assert before != after and len(after.split()) == 5, "Move and save the existing rectangle before export"
    print(f"{base}\n{final}\n{changed_label}\n- {before}\n+ {after}")


if __name__ == "__main__":
    if sys.argv[1] == "auto-export":
        with open("/state/auto-export.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            # Compose restarts this process after transport or worker failures.
            auto_export()
        sys.exit(0)
    with open("/state/workflow.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if FILE.exists():
            state.update(json.loads(FILE.read_text()))
        {"fill": fill, "verify": verify}[sys.argv[1]]()
