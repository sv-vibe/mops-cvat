#!/usr/bin/env bash
# Builds the fork server image: the whole CVAT backend built from the fork's tree by
# Dockerfile.server, a port of upstream's Dockerfile to Debian 12 with Python 3.12 from the
# official Python image. The server and every worker run this one image.
#
# With no overrides the build pulls the public bases named in Dockerfile.server, downloads and
# compiles OpenH264 and FFmpeg from github.com and the Python packages from PyPI. The build inside
# a closed network uses the same files: every input that network has to supply is a build argument
# of Dockerfile.server and an environment variable here of the same name, passed through when it
# is set. Nothing of such a network lives in this script or in the Dockerfile.
#
#   BASE_IMAGE, RUST_IMAGE, GOLANG_IMAGE  the three bases    default: the ARG defaults in
#                                                           Dockerfile.server
#   APT_REMOTE, APT_SECURITY_REMOTE       apt mirrors        default: the base's own sources
#   PIP_INDEX                             Python index       default: PyPI
#   GO_PROXY                              Go module proxy    default: proxy.golang.org
#   CARGO_INDEX                           cargo index        default: crates.io
#   GITHUB_PROXY                          github.com mirror  default: github.com itself
#
# MAKE_JOBS (default 5, upstream's make -j5) sets the parallel jobs of each compile step; the
# FFmpeg, wheel and Go stages run at the same time, so the build can use several times as many
# cores. The build needs network access and never pushes; SAVE=1 packages the result for transfer.
#
# The build context is the tracked files of the paths Dockerfile.server copies, as they are in
# the working tree. The script refuses to build when
# - upstream's Dockerfile differs from the one Dockerfile.server was ported from
#   (PORTED_FROM_SHA256): a release changed it, and the port must be reviewed first;
# - a file under the copied paths is not tracked (the image would lack it while the working
#   tree has it), or a tracked file there is missing from the working tree.
#
# The three bases are pulled before the build, so that a slow registry is retried here, once, and
# the log records the digest each reference resolved to. A base does not have to be pinned by
# digest: a tag is logged as what it resolved to, and the build is not refused either way.
#
# The build goes to a temporary tag. IMAGE is tagged only after these checks, each in a
# one-off container without network:
# - the image's bundle, from the server's own builder (verify/policy_bundle.sh from-image), holds
#   upstream's stock issue and comment policies, verified against release digests;
# - with analytics enabled the bundle also holds upstream's analytics policy;
# - lxml and xmlsec import successfully and report the same libxml2 version;
# - python and python3 are the venv's Python 3.12, and so are django-admin and uvicorn, the
#   programs the process configuration starts; supervisord runs; nginx -t accepts the image's
#   configuration as the unprivileged user;
# - no shared object under /opt/venv and no FFmpeg or OpenH264 library under /usr/lib has a
#   dependency that is not found (the libraries a wheel bundles in its .libs directory are
#   loaded through the wheel's own modules and are scanned with them);
# - Django sets up on the production settings with CVAT_ANALYTICS=1 and with 0, with the log
#   viewer installed and its route present exactly when analytics is enabled;
# - makemigrations --check --dry-run with analytics enabled finds no model change without a
#   migration (it needs no database: it warns that it cannot reach one and goes on).
# If one fails, the script removes only what this run built (the temporary tag; the image goes
# with it unless another tag names it), tags nothing, saves nothing and exits non-zero. An
# earlier image under IMAGE is left as it is. The build cache stays.
#
# A successful build's last line is its whole audit trail in one grep: the image and its id, the
# elapsed time of the run, the image size and the digest each base resolved to.
set -euo pipefail

# The wall clock of this whole run — context, pulls, build, checks — for the summary line.
SECONDS=0

IMAGE="${IMAGE:-mops-cvat/server:v2.74.1-local}"
MAKE_JOBS="${MAKE_JOBS:-5}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUNDLE="$ROOT/verify/policy_bundle.sh"

# sha256 of upstream's Dockerfile (v2.74.1) that Dockerfile.server is a port of. After porting
# a release's changes into Dockerfile.server, record the hash of its Dockerfile here.
PORTED_FROM_SHA256=fe7001ffb7fc99d882225863e621922c5db1cb217c3ea235d98d87b60f23fbea
# What Dockerfile.server copies from the context (cvat/ holds the requirements and nginx.conf).
COPIED=(
    backend_entrypoint.d cvat supervisord utils backend_entrypoint.sh
    components/analytics/clickhouse/init.py manage.py rqscheduler.py wait_for_deps.sh
)
# The three bases: an environment variable of the same name wins, otherwise the ARG default of
# Dockerfile.server is used, so the script and the Dockerfile cannot drift apart.
BASE_ARGS=(BASE_IMAGE RUST_IMAGE GOLANG_IMAGE)
# Every perimeter input: passed through as a build argument when the environment sets it, left out
# when it does not, which keeps the ARG's empty (public) default.
PERIMETER_ARGS=(APT_REMOTE APT_SECURITY_REMOTE PIP_INDEX GO_PROXY CARGO_INDEX GITHUB_PROXY)

if ! [[ "$MAKE_JOBS" =~ ^[1-9][0-9]*$ ]]; then
    echo "MAKE_JOBS must be a positive integer, not '$MAKE_JOBS'" >&2
    exit 1
fi

upstream_sha256="$(sha256sum "$ROOT/Dockerfile")"
upstream_sha256="${upstream_sha256%% *}"
if [ "$upstream_sha256" != "$PORTED_FROM_SHA256" ]; then
    echo "upstream's Dockerfile changed since Dockerfile.server was ported from it" >&2
    echo "  ported from sha256 $PORTED_FROM_SHA256, the tree has $upstream_sha256" >&2
    echo "port the change into Dockerfile.server, then record the new hash in this script" >&2
    exit 1
fi

# Resolve the bases and the build arguments. A base reference may be a tag or a tag pinned by
# digest, and its digest is recorded after the pull below rather than required here.
bases=()
build_args=(--build-arg "MAKE_JOBS=$MAKE_JOBS")
set_args=()
for arg in "${BASE_ARGS[@]}"; do
    ref="${!arg:-$(sed -n "s/^ARG $arg=//p" "$ROOT/Dockerfile.server")}"
    if [ -z "$ref" ]; then
        echo "Dockerfile.server: ARG $arg has no default, and $arg is not set in the environment" >&2
        exit 1
    fi
    bases+=("$arg=$ref")
    build_args+=(--build-arg "$arg=$ref")
done
for arg in "${PERIMETER_ARGS[@]}"; do
    value="${!arg:-}"
    if [ -n "$value" ]; then
        set_args+=("$arg")
        build_args+=(--build-arg "$arg=$value")
    fi
done

# Each git call's output goes to a variable first, so that a failing call stops the script.
untracked="$(git -C "$ROOT" ls-files --others --exclude-standard -- "${COPIED[@]}")"
if [ -n "$untracked" ]; then
    echo "these files are not tracked, so the image would lack them while the working tree has them:" >&2
    printf '%s\n' "$untracked" | sed 's/^/  /' >&2
    echo "add them (git add) or remove them, then build again" >&2
    exit 1
fi
deleted="$(git -C "$ROOT" ls-files --deleted -- "${COPIED[@]}")"
if [ -n "$deleted" ]; then
    echo "these tracked files are missing from the working tree:" >&2
    printf '%s\n' "$deleted" | sed 's/^/  /' >&2
    echo "restore them or remove them from the index (git rm), then build again" >&2
    exit 1
fi

work="$(mktemp -d)"
tmp_tag="cvat-server-build:$(date +%Y%m%d%H%M%S)-$$"
cleanup() {
    # Untags this run's build; the image goes only when no other tag (IMAGE included) names it.
    docker image rm "$tmp_tag" >/dev/null 2>&1 || true
    if [ -n "${archive_tmp:-}" ]; then rm -f -- "$archive_tmp"; fi
    rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# The build context: the tracked files of the copied paths, as they are in the working tree.
mkdir "$work/context"
git -C "$ROOT" ls-files -z -- "${COPIED[@]}" >"$work/files"
tar -C "$ROOT" -cf - --null --verbatim-files-from -T "$work/files" | tar -C "$work/context" -xf -
chmod -R u=rwX,go=rX "$work/context"
echo "context: $(tr -cd '\0' <"$work/files" | wc -c) tracked files of ${COPIED[*]}" >&2

if [ "${#set_args[@]}" -gt 0 ]; then
    echo "inputs from the environment: ${set_args[*]}" >&2
else
    echo "inputs from the environment: none (public defaults of Dockerfile.server)" >&2
fi

# Pull the three bases before the build, so that a slow TLS handshake to a registry is retried
# here, once, before the build itself sees it. The digest each reference resolved to is recorded
# in the log — per pull here and once more in the summary line at the end: a tag is not a digest,
# so this is the record of what was built from.
base_digests=""
for entry in "${bases[@]}"; do
    arg="${entry%%=*}"
    ref="${entry#*=}"
    echo "pulling base $arg: $ref" >&2
    if ! docker pull -q "$ref" >/dev/null; then
        echo "  pull failed once; retrying (a slow TLS handshake to the registry)" >&2
        docker pull -q "$ref" >/dev/null
    fi
    resolved="$(docker image inspect --format '{{range .RepoDigests}}{{.}} {{end}}' "$ref" 2>/dev/null || true)"
    resolved="${resolved% }"
    if [ -z "$resolved" ]; then
        # A reference this daemon has no repo digest for (a locally built image, for one).
        resolved="$(docker image inspect --format '{{.Id}}' "$ref")"
    fi
    echo "resolved to $resolved" >&2
    base_digests+="${base_digests:+ }$arg=$resolved"
done

# Docker 23 taught `docker build` the --provenance flag. An older client rejects it outright, and
# there it cannot request attestations anyway, so the flag is passed only where it exists. The CI
# runner's client is one of them: the first pipeline died at argument parsing, before a build step.
# The help text is captured first: piping it into `grep -q` would let grep exit early and SIGPIPE
# the client, and `pipefail` would then read success as failure and drop the flag.
build_help="$(docker build --help 2>&1 || true)"
build_flags=(--pull=false)
if printf '%s\n' "$build_help" | grep -q -- '--provenance'; then
    build_flags+=(--provenance=false)
    echo "docker build accepts --provenance: attestations off" >&2
else
    echo "this docker client predates --provenance: building without the flag" >&2
fi

# BuildKit mounts these files only on the relevant instructions.
for key in CA_FILE APT_AUTH_FILE PIP_NETRC_FILE CARGO_CREDENTIALS_FILE GO_NETRC_FILE ARCHIVE_NETRC_FILE; do
    if [[ -n "${!key:-}" ]]; then
        build_args+=(--secret "id=$key,src=${!key}")
    fi
done
DOCKER_BUILDKIT=1 docker build \
    "${build_flags[@]}" \
    "${build_args[@]}" \
    --iidfile "$work/id" \
    -t "$tmp_tag" \
    -f "$ROOT/Dockerfile.server" \
    "$work/context"

# The image as this daemon stored it, by the tag the checks below run it by. An --iidfile digest
# cannot be used to tag: a daemon records the digest of the manifest BuildKit solved, which its
# classic image store does not keep as an image, so tagging by it fails with "No such image". The
# iidfile is the fallback for a daemon that reports the tag differently.
built="$(docker image inspect --format '{{.Id}}' "$tmp_tag" 2>/dev/null || true)"
if [ -z "$built" ] && [ -s "$work/id" ]; then
    built="$(cat "$work/id")"
    echo "no stored image reports the tag $tmp_tag; using the iidfile's id $built" >&2
fi
if [ -z "$built" ]; then
    echo "the build produced no image id: nothing to check or tag" >&2
    exit 1
fi

# A one-off container of the build: no network, one CPU, the image's own user.
in_image() {
    docker run --rm --network none --cpus=1 "$@"
}

status=0
echo "checking the bundle of the build ($built) against upstream's stock issue and comment policies" >&2
{ "$BUNDLE" from-image "$tmp_tag" >"$work/fork.tar.gz" && "$BUNDLE" check --stock <"$work/fork.tar.gz"; } || status=1
echo "checking the bundle of the build with analytics enabled against upstream's analytics policy" >&2
{ "$BUNDLE" from-image "$tmp_tag" analytics >"$work/analytics.tar.gz" && "$BUNDLE" check-analytics --stock <"$work/analytics.tar.gz"; } || status=1

echo "checking that CVAT's programs run on the venv's Python 3.12" >&2
in_image --entrypoint /bin/sh "$tmp_tag" -c '
fail=0
for p in python python3 django-admin uvicorn; do
    w="$(command -v "$p")" || { echo "MISSING  $p is not on PATH"; fail=1; continue; }
    case "$w" in
    /opt/venv/bin/*) echo "ok       $p -> $w" ;;
    *) echo "WRONG    $p -> $w (not the venv)"; fail=1 ;;
    esac
done
for s in django-admin uvicorn; do
    w="$(command -v "$s")" || continue
    IFS= read -r line < "$w"
    case "$line" in
    "#!/opt/venv/bin/python"*) echo "ok       $s runs on ${line#??}" ;;
    *) echo "WRONG    $s runs on ${line#??}"; fail=1 ;;
    esac
done
for p in python python3; do
    v="$("$p" -c "import sys; print(\"%d.%d\" % sys.version_info[:2])")"
    if [ "$v" = 3.12 ]; then echo "ok       $p is Python $v"; else echo "WRONG    $p is Python $v"; fail=1; fi
done
if v="$(supervisord --version 2>&1)"; then echo "ok       supervisord $v"; else echo "WRONG    supervisord does not run: $v"; fail=1; fi
if v="$(nginx -t 2>&1)"; then echo "ok       nginx -t accepts /etc/nginx/nginx.conf"; else echo "WRONG    nginx -t: $v"; fail=1; fi
exit "$fail"' || status=1

echo "checking the shared objects of the venv and of FFmpeg for missing dependencies" >&2
in_image --entrypoint /bin/sh "$tmp_tag" -c '
libs="$(ls /usr/lib/libav*.so* /usr/lib/libsw*.so* /usr/lib/libopenh264.so* 2>/dev/null)"
if [ -z "$libs" ]; then echo "MISSING  no FFmpeg or OpenH264 library under /usr/lib"; exit 1; fi
{ printf "%s\n" "$libs"; find /opt/venv -type f -name "*.so*" ! -path "*.libs/*"; } | {
    n=0 bad=0
    while IFS= read -r f; do
        n=$((n + 1))
        # Judged by the output alone: ldd exits 0 when a dependency is not found.
        out="$(ldd "$f" 2>&1)" || true
        case "$out" in *"not a dynamic executable"*) continue ;; esac
        missing="$(printf "%s\n" "$out" | grep "not found")" || continue
        echo "MISSING  $f:"; printf "%s\n" "$missing"
        bad=1
    done
    if [ "$bad" = 0 ]; then echo "ok       $n shared objects scanned"; else echo "WRONG    $n shared objects scanned"; fi
    exit "$bad"
}' || status=1

for analytics in 1 0; do
    echo "checking that Django sets up on the production settings with CVAT_ANALYTICS=$analytics" >&2
    in_image -w /opt/cvat -e "CVAT_ANALYTICS=$analytics" --entrypoint /opt/venv/bin/python "$tmp_tag" -c '
import os

import django
from lxml import etree
import xmlsec

django.setup()
from django.apps import apps
from django.conf import settings
from django.urls import Resolver404, resolve
on = os.environ["CVAT_ANALYTICS"] == "1"
installed = apps.is_installed("cvat.apps.log_viewer")
try:
    resolve("/analytics")
    routed = True
except Resolver404:
    routed = False
assert etree.LIBXML_VERSION == xmlsec.get_libxml_version()
assert settings.ANALYTICS_ENABLED == on
print(f"CVAT_ANALYTICS={int(on)}: log viewer installed: {installed}, its route present: {routed}")
raise SystemExit(0 if installed == on and routed == on else 1)' || status=1
done

echo "checking that no model change lacks a migration (no database: a warning about it is expected)" >&2
in_image -w /opt/cvat -e CVAT_ANALYTICS=1 --entrypoint /opt/venv/bin/python "$tmp_tag" \
    manage.py makemigrations --check --dry-run || status=1

if [ "$status" != 0 ]; then
    echo "a check failed: this run's build $built was not tagged and nothing was saved" >&2
    earlier="$(docker image inspect --format '{{.Id}}' "$IMAGE" 2>/dev/null || true)"
    if [ -z "$earlier" ]; then
        echo "no image is under $IMAGE" >&2
    elif [ "$earlier" = "$built" ]; then
        echo "$IMAGE still names $earlier, which is identical to this run's build and failed its checks" >&2
    else
        echo "$IMAGE still names the earlier build $earlier; this run did not check that build" >&2
    fi
    exit 1
fi

size="$(docker image inspect --format '{{.Size}}' "$tmp_tag")"
docker tag "$built" "$IMAGE"

# Only needed when the image has to cross the air gap
if [ "${SAVE:-0}" = 1 ]; then
    archive="$ROOT/${IMAGE//[:\/]/-}.tar.gz"
    archive_tmp="$(mktemp -- "${archive}.XXXXXX")"
    docker save "$IMAGE" | gzip > "$archive_tmp"
    mv -f -- "$archive_tmp" "$archive"
    echo "saved ${archive##*/}"
fi

echo "built $IMAGE ($built) from the fork's tree in ${SECONDS}s; every check passed; image size ${size} bytes; base digests: ${base_digests}"
