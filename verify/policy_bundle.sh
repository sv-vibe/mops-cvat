#!/usr/bin/env bash
# Checks that an OPA bundle built or served by the CVAT server carries the tree's issue and
# comment policies, each compared byte for byte by itself.
#
#   verify/policy_bundle.sh from-image IMAGE [analytics]
#                                              writes the bundle that the server's own builder
#                                              (get_opa_bundle) makes in IMAGE to stdout: a
#                                              one-off container, no mounts, no network. With
#                                              `analytics` the server is configured as where
#                                              analytics is enabled, which is where the log
#                                              viewer is installed and loads its policy
#   verify/policy_bundle.sh check [REF|--stock]        reads a bundle (tar.gz) on stdin and compares
#                                              rules/issues.rego and rules/comments.rego with
#                                              the files in the working tree, or with
#                                              the files of an upstream release tag REF
#                                              or with the v2.74.1 digests using --stock
#   verify/policy_bundle.sh check-analytics [REF|--stock]
#                                              reads a bundle on stdin and compares the issue,
#                                              comment and analytics policies with the files in
#                                              the working tree, in release tag REF, or
#                                              with the v2.74.1 digests using --stock
#
# Before comparing, every check refuses a bundle that is not a readable archive, that holds an
# entry other than a regular file or a directory anywhere (a link would be followed on
# extraction), a name that leaves the archive's root, or two file entries whose names are one
# name once normalised (extraction would keep only the last).
#
# A served bundle is checked the same way: curl -s <api>/auth/rules | verify/policy_bundle.sh check
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Paths in the tree. The bundle holds each under rules/<name>.
POLICY_PATHS=(cvat/apps/engine/rules/issues.rego cvat/apps/engine/rules/comments.rego)
ANALYTICS_PATHS=("${POLICY_PATHS[@]}" cvat/apps/log_viewer/rules/analytics.rego)
# sha256 of the three policy files at v2.74.1, for vendored source without Git tags.
declare -Ar STOCK_SHA256=(
    [issues.rego]=2708bc2c5dac18c831f5b563fea77b20a55da41ee23f54e5d04ac806449dcc8f
    [comments.rego]=b09f03f47d3e621c0c0bcf1be85fa61d75f7eafb5fe4ea3229505e3f15402d06
    [analytics.rego]=054bd3acb57459baef2f2cfcc7224be34ad61cc96ad4ba6a9f2775172a13ad24
)

# Judges the archive's listing before anything is extracted ($1 is the archive). Each entry's
# name is normalised as extraction resolves it (a leading ./ or /, a doubled /, a . segment), so
# two spellings of one name are one name. Refused: an entry that is neither a regular file nor
# a directory, wherever it sits (a link to a directory would be followed on extraction), a name
# that leaves the archive's root, and two file entries of one name (extraction keeps the last).
check_listing() {
    python3 -I -c '
import posixpath, sys, tarfile
from collections import Counter
try:
    with tarfile.open(sys.argv[1], "r:gz") as t:
        members = t.getmembers()
except (tarfile.TarError, OSError, EOFError) as exc:
    sys.exit(f"not a readable bundle archive: {exc}")
problems, files = [], Counter()
for m in members:
    name = posixpath.normpath(m.name.lstrip("/") or ".")
    if not (m.isreg() or m.isdir()):
        kind = "link" if m.issym() or m.islnk() else "other"
        problems.append(f"NOT FILE {m.name} ({kind}: only regular files and directories are read)")
    if name == ".." or name.startswith("../"):
        problems.append(f"OUTSIDE  {m.name} (leaves the bundle)")
    if not m.isdir():
        files[name] += 1
for name, count in sorted(files.items()):
    if count > 1:
        problems.append(f"TWICE    {name} ({count} entries of one name)")
for problem in problems:
    print(problem, file=sys.stderr)
sys.exit(1 if problems else 0)
' "$1"
}

# Compares the listed policies with the working tree, a Git ref or the stock digests.
compare_bundle() {
    local ref="$1" status=0 path name actual_file
    shift
    work=$(mktemp -d)  # global: the EXIT trap reads it
    trap 'rm -rf "$work"' EXIT
    cat > "$work/bundle.tar.gz"
    check_listing "$work/bundle.tar.gz" || exit 1
    mkdir "$work/bundle" "$work/expected"
    tar xzf "$work/bundle.tar.gz" -C "$work/bundle"
    for path in "$@"; do
        name="${path##*/}"
        actual_file="$work/bundle/rules/$name"
        if [ ! -f "$actual_file" ]; then
            echo "missing  rules/$name" >&2
            status=1
            continue
        fi
        if [ "$ref" = --stock ]; then
            if printf '%s  %s\n' "${STOCK_SHA256[$name]}" "$actual_file" | sha256sum --check --status; then
                echo "equal    rules/$name = v2.74.1:$path"
            else
                echo "DIFFERS  rules/$name != v2.74.1:$path" >&2
                status=1
            fi
            continue
        fi
        if [ -n "$ref" ]; then
            git -C "$ROOT" show "$ref:$path" > "$work/expected/$name"
        else
            cp "$ROOT/$path" "$work/expected/$name"
        fi
        if cmp -s "$work/expected/$name" "$actual_file"; then
            echo "equal    rules/$name = ${ref:-tree}:$path"
        else
            echo "DIFFERS  rules/$name != ${ref:-tree}:$path" >&2
            status=1
        fi
    done
    if [ "$ref" = --stock ] && [ "$#" -eq "${#POLICY_PATHS[@]}" ] &&
        [ -e "$work/bundle/rules/analytics.rego" ]; then
        echo "unexpected rules/analytics.rego with analytics disabled" >&2
        status=1
    fi
    exit "$status"
}

case "${1:-}" in
from-image)
    image="${2:?usage: $0 from-image IMAGE [analytics]}"
    analytics=(-e CVAT_ANALYTICS=0)
    case "${3:-}" in
    "") ;;
    analytics) analytics=(-e CVAT_ANALYTICS=1) ;;
    *) echo "usage: $0 from-image IMAGE [analytics]" >&2; exit 2 ;;
    esac
    docker run --rm --network none --cpus=1 -w /opt/cvat "${analytics[@]}" \
        --entrypoint /opt/venv/bin/python "$image" -c '
import os, sys, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "cvat.settings.production")
django.setup()
from cvat.apps.iam.utils import get_opa_bundle
sys.stdout.buffer.write(get_opa_bundle()[0])'
    ;;
check)
    compare_bundle "${2:-}" "${POLICY_PATHS[@]}"
    ;;
check-analytics)
    compare_bundle "${2:-}" "${ANALYTICS_PATHS[@]}"
    ;;
*)
    echo "usage: $0 from-image IMAGE [analytics] | check [REF|--stock] | check-analytics [REF|--stock]" >&2
    exit 2
    ;;
esac
