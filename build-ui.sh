#!/usr/bin/env bash
# Builds the stock CVAT frontend image with CVAT's own Dockerfile, so the whole
# bundle is compiled inside the image. The build context is the repository root, cut down
# to the frontend packages by Dockerfile.ui.dockerignore.
#
# With no overrides the build pulls the public bases and installs from the public npm registry.
# The build inside a closed network uses the same files: every input that network has to supply is
# a build argument of Dockerfile.ui and an environment variable here of the same name, passed
# through when it is set. Nothing of such a network lives in this script or in the Dockerfile.
#
#   NODE_IMAGE     the build stage's base     default here: node:24.19.0-slim
#   NGINX_IMAGE    the runtime stage's base   default: the ARG default in Dockerfile.ui
#   NPM_REGISTRY   npm, yarn and corepack     default: each tool's own registry
#
# SAVE=1 packages the result for transfer; the build never pushes.
set -euo pipefail

IMAGE="${IMAGE:-mops-cvat/ui:v2.74.1}"
# Dockerfile.ui bases on the floating node:lts-slim tag; pin it here so the image is
# reproducible. CVAT documents Node 20 as the minimum.
NODE_IMAGE="${NODE_IMAGE:-node:24.19.0-slim}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

cd "$ROOT"
build_args=(--build-arg "NODE_IMAGE=$NODE_IMAGE" --build-arg SOURCE_MAPS_ENABLED=false)
set_args=()
# NGINX_IMAGE and NPM_REGISTRY are passed only when the environment sets them, so that an unset
# variable keeps the ARG's public default.
for arg in NGINX_IMAGE NPM_REGISTRY; do
    value="${!arg:-}"
    if [ -n "$value" ]; then
        set_args+=("$arg")
        build_args+=(--build-arg "$arg=$value")
    fi
done
if [ "${#set_args[@]}" -gt 0 ]; then
    echo "inputs from the environment: ${set_args[*]}" >&2
fi

# BuildKit mounts these files only on the relevant instructions.
for key in CA_FILE NPM_CONFIG_FILE NPM_TOKEN_FILE; do
    if [[ -n "${!key:-}" ]]; then
        build_args+=(--secret "id=$key,src=${!key}")
    fi
done
DOCKER_BUILDKIT=1 docker build \
    "${build_args[@]}" \
    -f Dockerfile.ui \
    -t "$IMAGE" \
    .

echo "built $IMAGE on $NODE_IMAGE"

# Publish the archive after docker save and gzip both succeed.
if [ "${SAVE:-0}" = 1 ]; then
    archive="${IMAGE//[:\/]/-}.tar.gz"
    partial="$(mktemp -- "./.mops-cvat-ui.XXXXXXXX")"
    trap 'rm -f -- "$partial"' EXIT
    trap 'exit 130' INT TERM
    docker save "$IMAGE" | gzip > "$partial"
    mv -f -- "$partial" "$archive"
    echo "saved $archive"
fi
