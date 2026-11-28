#!/bin/bash

CLICKHOUSE_DB="${CLICKHOUSE_DB:-cvat}"

# Bitnami removes the default user when a named admin user is configured.
clickhouse-client --host 127.0.0.1 --port "${CLICKHOUSE_TCP_PORT:-9000}" \
    --user "${CLICKHOUSE_ADMIN_USER:-default}" --password "${CLICKHOUSE_ADMIN_PASSWORD:-}" \
    --multiquery <<SQL
CREATE DATABASE IF NOT EXISTS ${CLICKHOUSE_DB};
CREATE TABLE IF NOT EXISTS ${CLICKHOUSE_DB}.events
(
    \`scope\` String NOT NULL,
    \`obj_name\` String NULL,
    \`obj_id\` UInt64 NULL,
    \`obj_val\` String NULL,
    \`source\` String NOT NULL,
    \`timestamp\` DateTime64(3, 'Etc/UTC') NOT NULL,
    \`count\` UInt16 NULL,
    \`duration\` UInt32 DEFAULT toUInt32(0),
    \`project_id\` UInt64 NULL,
    \`task_id\` UInt64 NULL,
    \`job_id\` UInt64 NULL,
    \`user_id\` UInt64 NULL,
    \`user_name\` String NULL,
    \`user_email\` String NULL,
    \`org_id\` UInt64 NULL,
    \`org_slug\` String NULL,
    \`payload\` String NULL
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(timestamp)
ORDER BY (timestamp)
SETTINGS index_granularity = 8192;
SQL
