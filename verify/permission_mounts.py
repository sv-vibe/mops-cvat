"""Render component-specific permission mounts and check every backend init container."""
import subprocess
from pathlib import Path

import yaml


def main():
    root = Path(__file__).resolve().parents[1]
    command = ["helm", "template", "mount-check", str(root / "helm-chart"), "--set", "analytics.enabled=true"]
    for component, volume in (("", "common"), (".server", "server-only"), (".worker.export", "export-only")):
        base = f"cvat.backend{component}"
        command += ["--set-json", f'{base}.additionalVolumes=[{{"name":"{volume}","emptyDir":{{}}}}]',
                    "--set-json", f'{base}.additionalVolumeMounts=[{{"name":"{volume}","mountPath":"/{volume}"}}]']
    rendered = subprocess.check_output(command, text=True)
    tested = set()
    for doc in yaml.safe_load_all(rendered):
        if not doc or doc["kind"] != "Deployment":
            continue
        spec = doc["spec"]["template"]["spec"]
        init = next((c for c in spec.get("initContainers") or [] if c["name"] == "user-data-permission-fix"), None)
        if init is None:
            continue
        deployment = doc["metadata"]["name"]
        volumes = {v["name"] for v in spec["volumes"]}
        mounts = {m["name"] for m in init["volumeMounts"]}
        assert mounts <= volumes, (deployment, mounts - volumes)
        assert "common" in mounts, deployment
        assert ("server-only" in mounts) == deployment.endswith("backend-server"), deployment
        assert ("export-only" in mounts) == deployment.endswith("worker-export"), deployment
        tested.add(deployment)
    assert {"mount-check-backend-server", "mount-check-backend-worker-export"} <= tested, tested
    print(f"Verified permission mounts in {len(tested)} deployments")


if __name__ == "__main__":
    main()
