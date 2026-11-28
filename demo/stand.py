"""Operate one checkout-local CVAT demo using literal site settings."""

import hmac
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
SOURCES = ["APT_REMOTE", "APT_SECURITY_REMOTE", "PIP_INDEX", "GO_PROXY", "CARGO_INDEX", "NPM_REGISTRY", "GITHUB_PROXY"]
BASES = ["BASE_IMAGE", "RUST_IMAGE", "GOLANG_IMAGE", "NODE_IMAGE", "NGINX_IMAGE"]
OUTPUTS = ["SERVER_IMAGE", "UI_IMAGE"]
RUNTIME = OUTPUTS + [
    "POSTGRES_IMAGE",
    "REDIS_IMAGE",
    "KVROCKS_IMAGE",
    "OPA_IMAGE",
    "TRAEFIK_IMAGE",
    "LAKEFS_IMAGE",
    "MINIO_IMAGE",
]


def read_env(path):
    values = {}
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not re.fullmatch("[A-Z][A-Z_0-9]*", key) or key in values:
            sys.exit(f"{path.name}:{number}: invalid or repeated setting")
        values[key] = value.strip()
    return values


def image_host(ref):
    # Docker treats the first component as a registry when it is a host, a
    # host:port, localhost, or contains uppercase letters. Digest and tag are optional.
    name, sep, digest = ref.partition("@")
    if sep and not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError
    prefix, slash, tail = name.rpartition("/")
    last, tag_sep, tag = tail.partition(":")
    if tag_sep and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag):
        raise ValueError
    path = (prefix + slash + last).split("/")
    first = path[0]
    host = "docker.io"
    if len(path) > 1 and ("." in first or ":" in first or first == "localhost" or first.lower() != first):
        authority = urlsplit("//" + path.pop(0))
        if not authority.hostname or authority.username is not None or authority.port == 0:
            raise ValueError
        if not re.fullmatch(r"(?:[A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(?::[0-9]+)?", first):
            raise ValueError
        host = authority.hostname
    component = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
    if not all(re.fullmatch(component, part) for part in path):
        raise ValueError
    return "docker.io" if host == "index.docker.io" else host


def configuration(build):
    defaults = read_env(HERE / "demo.env.example")
    site = Path(os.environ.get("DEMO_ENV_FILE", HERE / "demo.env")).resolve()
    if "DEMO_ENV_FILE" in os.environ and not site.is_file():
        sys.exit("DEMO_ENV_FILE is unavailable")
    custom = read_env(site) if site.exists() else {}
    cfg = defaults | custom
    errors = [f"unknown setting {k}" for k in custom.keys() - defaults.keys()]
    if cfg["CLOSED_SITE"] not in ("0", "1"):
        errors.append("CLOSED_SITE must be 0 or 1")
    closed = cfg["CLOSED_SITE"] == "1"
    allowed = {h.strip().lower() for h in cfg["APPROVED_HOSTS"].split(",") if h.strip()}
    if closed and not allowed:
        errors.append("APPROVED_HOSTS is empty")
    required = BASES + OUTPUTS + SOURCES if build else RUNTIME
    for key in required:
        value = cfg[key]
        if not value:
            errors.append(f"{key} is empty")
            continue
        if key in SOURCES:
            try:
                url = urlsplit(value.removeprefix("sparse+") if key == "CARGO_INDEX" else value)
                port = url.port  # Validate port syntax as well as the hostname.
            except ValueError:
                errors.append(f"{key} has an invalid source URL")
                continue
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or port == 0
                or url.username is not None
                or url.query
                or url.fragment
                or re.search(r"[\s|,\\]", value)
            ):
                errors.append(f"{key} needs a single credential-free HTTP(S) source")
                continue
            host = url.hostname
        else:
            try:
                host = image_host(value)
                if build and key in OUTPUTS and "@" in value:
                    raise ValueError
            except ValueError:
                errors.append(f"{key} needs a valid image reference (build outputs require tags)")
                continue
        if closed and host.lower() not in allowed:
            errors.append(f"{key}: unapproved host {host}")
    if build:
        for key in [k for k in defaults if k.endswith("_FILE") and cfg[k]]:
            path = (site.parent / cfg[key]).resolve()
            if not path.is_file() or not os.access(path, os.R_OK):
                errors.append(f"{key}: file unavailable")
            cfg[key] = str(path)
    if not re.fullmatch(r"cvat-demo-[a-z0-9][a-z0-9-]*", cfg["DEMO_PROJECT"]):
        errors.append("DEMO_PROJECT must start with cvat-demo- and use lowercase letters, digits or hyphens")
    ports = [cfg[k] for k in ("CVAT_PORT", "LAKEFS_PORT")]
    if len(set(ports)) != 2 or any(not p.isdecimal() or not 0 < int(p) < 65536 for p in ports):
        errors.append("CVAT_PORT and LAKEFS_PORT must be distinct valid ports")
    if errors:
        sys.exit("\n".join(errors))
    return cfg


def credentials(project):
    directory = HERE / ".local" / project
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "credentials.json"
    if not path.exists():
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as f:
            keys = (
                "CVAT_PASSWORD",
                "MINIO_PASSWORD",
                "DB_PASSWORD",
                "LAKEFS_ENCRYPTION",
                "LAKEFS_KEY",
                "LAKEFS_PASSWORD",
            )
            json.dump({key: secrets.token_hex(10 if key == "LAKEFS_KEY" else 20) for key in keys}, f)
        try:
            os.link(f.name, path)
        except FileExistsError:
            pass
        finally:
            os.unlink(f.name)
    return json.loads(path.read_text())


def main(command, *args):
    cfg = configuration(command == "build")
    project = cfg["DEMO_PROJECT"]
    if command == "credentials":
        source = HERE / ".local" / project / "credentials.json"
        if not source.is_file():
            sys.exit(f"Run stand.sh up and fill.sh for {project} first.")
        keys = json.loads(source.read_text())
        path = HERE / f"{project}.credentials.local.md"
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=HERE, suffix=".credentials.local.md", delete=False
        ) as output:
            output.write(
                f"# Service logins for {project}\n\n"
                "| Service | Address | Username or access key | Password or secret key |\n"
                "| --- | --- | --- | --- |\n"
                f"| CVAT | [Open CVAT](http://localhost:{cfg['CVAT_PORT']}) | `presenter` | `{keys['CVAT_PASSWORD']}` |\n"
                f"| lakeFS | [Open lakeFS](http://localhost:{cfg['LAKEFS_PORT']}) | `{keys['LAKEFS_KEY']}` | `{keys['LAKEFS_PASSWORD']}` |\n"
                f"| MinIO S3 API | `http://minio:9000` | `stand-minio` | `{keys['MINIO_PASSWORD']}` |\n"
                f"| PostgreSQL | `db:5432`, database `cvat` | `root` | `{keys['DB_PASSWORD']}` |\n\n"
                "Open the browser links on the Docker host. Connect to MinIO and PostgreSQL from the Compose network.\n"
            )
        os.replace(output.name, path)
        print(path)
        return
    env = os.environ | cfg
    # Prevent unrelated Compose overrides or automatic .env discovery.
    prefix = ["docker", "compose", "--env-file", "/dev/null", "-p", project, "-f", str(HERE / "compose.yaml")]

    def run(argv, **kw):
        return subprocess.run(argv, env=env, check=True, **kw)

    def compose(*argv, **kw):
        return run(prefix + list(argv), **kw)

    if command == "build":
        for image, script in zip(OUTPUTS, ("build-server.sh", "build-ui.sh")):
            env.update(IMAGE=cfg[image], SAVE="0")
            run([str(HERE.parent / script)])
        return
    if command not in ("preflight", "images", "up", "down", "status", "logs", "reset", "fill", "verify"):
        sys.exit(
            "Use preflight | build | images | up | status | logs [SERVICE] | credentials | fill | verify | down | reset PROJECT"
        )
    env.update(credentials(project))
    # Derive a separate blockstore password, stable across upgrades of existing volumes.
    env["BLOCKSTORE_PASSWORD"] = hmac.digest(env["MINIO_PASSWORD"].encode(), b"lakefs-blockstore-v1", "sha256").hex()
    if command == "images":
        compose("--profile", "tools", "config", "--images")
    elif command in ("up", "preflight"):
        compose("version")
        compose("--profile", "tools", "config", "--images")
        for key in SOURCES:
            # Prebuilt startup ignores malformed or unavailable build-only settings.
            try:
                url = urlsplit(cfg[key].removeprefix("sparse+"))
                display = (
                    f"{url.scheme}://{url.netloc}{url.path}"
                    if url.hostname and url.username is None and not url.query and not url.fragment
                    else "(redacted or unset)"
                )
            except ValueError:
                display = "(invalid build setting)"
            print(f"{key}: {display} (build only)", flush=True)
        router = compose("ps", "--status", "running", "-q", "router", capture_output=True, text=True).stdout.strip()
        bindings = {}
        if router:
            bindings = json.loads(
                run(
                    ["docker", "inspect", "--format", "{{json .NetworkSettings.Ports}}", router],
                    capture_output=True,
                    text=True,
                ).stdout
            )
        for port, key in (("8080/tcp", "CVAT_PORT"), ("8000/tcp", "LAKEFS_PORT")):
            if any(b["HostPort"] == cfg[key] for b in bindings.get(port) or []):
                continue
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.bind(("127.0.0.1", int(cfg[key])))
                except OSError as exc:
                    sys.exit(f"{key}={cfg[key]} cannot bind on loopback: {exc}")
        for key in RUNTIME:
            ref = cfg[key]
            if subprocess.run(
                ["docker", "image", "inspect", ref], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            ).returncode:
                if command == "preflight":
                    run(["docker", "manifest", "inspect", ref], stdout=subprocess.DEVNULL)
                else:
                    run(["docker", "pull", ref])
        if command == "preflight":
            return
        compose("up", "-d", "--pull", "never", "--wait", "--wait-timeout", "240")
        compose("exec", "-T", "-e", "BLOCKSTORE_PASSWORD", "minio", "sh", "/etc/demo/prepare-minio.sh")
        for port, path in (
            (cfg["CVAT_PORT"], "/"),
            (cfg["CVAT_PORT"], "/api/server/health/"),
            (cfg["LAKEFS_PORT"], "/api/v1/healthcheck"),
        ):
            url = f"http://127.0.0.1:{port}{path}"
            deadline = time.monotonic() + 30
            while True:
                try:
                    with urllib.request.urlopen(url, timeout=4) as response:
                        if response.status in (200, 204):
                            break
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    sys.exit(f"Readiness timeout: {url}. Inspect router, ui, cvat-server and lakefs logs.")
                time.sleep(1)
        print(f"CVAT http://localhost:{cfg['CVAT_PORT']}   lakeFS http://localhost:{cfg['LAKEFS_PORT']}")
    elif command == "reset":
        if args != (project,):
            sys.exit(f"To delete this demo and all its volumes: stand.sh reset {project}")
        compose("--profile", "tools", "down", "--volumes")
    elif command == "logs":
        compose("logs", "--tail", "60", *args)
    elif command == "status":
        compose("ps", "-a")
    elif command == "down":
        compose("down")
    else:
        if command == "fill":
            # The password travels through the process environment, never argv or stdout.
            env["DJANGO_SUPERUSER_PASSWORD"] = env["CVAT_PASSWORD"]
            compose(
                "exec",
                "-T",
                "-e",
                "DJANGO_SUPERUSER_PASSWORD",
                "cvat-server",
                "bash",
                "-ec",
                """if ! django-admin shell -c 'from django.contrib.auth import get_user_model; import sys; sys.exit(not get_user_model().objects.filter(username="presenter").exists())'; then
                    django-admin createsuperuser --noinput --username presenter --email presenter@example.invalid; fi""",
            )
        compose("--profile", "tools", "run", "--rm", "--no-deps", "-T", "--pull", "never", "client", command, *args)


if __name__ == "__main__":
    try:
        main(*(sys.argv[1:] or ["help"]))
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        sys.exit(f"{exc}\nFor runtime diagnostics run stand.sh status and stand.sh logs SERVICE.")
