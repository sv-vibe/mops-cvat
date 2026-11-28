#!/bin/sh
# Use mc from the pinned MinIO image. Keep its temporary alias configuration private.
set -eu
umask 077
MC_CONFIG_DIR=$(mktemp -d)
export MC_CONFIG_DIR
trap 'rm -rf "$MC_CONFIG_DIR"' EXIT
mc alias set local http://localhost:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null
mc admin policy create local lakefs-blockstore /etc/demo/blockstore-policy.json >/dev/null
mc admin user add local lakefs-blockstore "$BLOCKSTORE_PASSWORD" >/dev/null
mc admin policy attach local lakefs-blockstore --user lakefs-blockstore >/dev/null
