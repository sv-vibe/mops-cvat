# Run the acceptance-triggered publication demo in its own Compose project

The demo stand supplies CVAT, lakeFS and object storage with one site configuration and an isolated set of volumes. Its fill workflow publishes a baseline and leaves a prepared reannotation for the presenter. A demo service polls the prepared job, submits the existing export request when it observes completed acceptance and persists the cycle's UUID so restarting the watcher can resume the same publication.

The watcher records a completed cycle only when the publisher returns `published`. If acceptance produces `unchanged`, it raises before recording a commit, retries the same UUID after restart and cannot rearm that assignment on reopen. [Open watcher issue](https://github.com/sv-vibe/mops-cvat/issues/18).

Implementation references include [stand services](../../demo/compose.yaml), [site configuration](../../demo/demo.env.example), [workflow and watcher](../../demo/workflow.py), [presenter sequence](../../demo/README.md).

Verification references include [verification entry point](../../demo/verify.sh), [observed restart and rearm](../../docs/evidence/2026-11-29-compose-acceptance-export.md).
