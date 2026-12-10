# Current feature verification plan

The baseline is mops-cvat on `develop` at [24306db2881a](https://github.com/sv-vibe/mops-cvat/tree/24306db2881a5d0547c6746e6438ea8c0ee59978), based on CVAT Community v2.74.1. Use the [decision index](../adr/README.md) to identify the affected behavior and source links. These are repeatable acceptance checks for future changes. Their inclusion records no test execution at this revision.

Start with the [integration test harness](../../tests/python/README.md). The [publication evidence](../evidence/2026-11-28-lakefs-yolo-prototype.md) supplies targeted Django, REST and UI commands and their original environment. The [demo walkthrough](../../demo/README.md) supplies the separate Compose rehearsal. Historical test results are tied to the revisions in each report.

| Decision | Acceptance scenario |
| --- | --- |
| [ADR 0002](../adr/0002-scope-work-to-organizations.md) | Use a personal and an organization context. Invite, accept and remove a member. Confirm that assignments, list visibility and a token's access follow the caller's effective permissions. |
| [ADR 0003](../adr/0003-edit-annotations-in-jobs.md) | Create a labeled task and assign a job. Open, edit, save and reopen representative 2D shapes/tracks, a 3D cuboid and an audio interval. Exercise undo in the active editing session. |
| [ADR 0004](../adr/0004-queue-media-and-dataset-transfers.md) | Upload media, create a task, read frames, export a supported dataset and import it again. Restore a backup and inspect the resulting labels and media. Check the request result and a failed transfer. |
| [ADR 0005](../adr/0005-compare-and-merge-job-annotations.md) | Create validation data, compare job annotations and inspect disagreements. Exercise consensus separately by merging replicas and reading the parent job. Check that project/task requirements apply at the intended level. |
| [ADR 0006](../adr/0006-expose-client-and-model-interfaces.md) | Use an SDK/CLI task operation against the same API as the UI. Run the SDK auto-annotation cases locally. When Nuclio is enabled, verify discovery and invocation against a deployed function. |
| [ADR 0007](../adr/0007-separate-events-from-annotation-state.md) | Exercise webhook delivery and redelivery and export an audit event. With analytics enabled, check the selected user's dashboard access and event visibility in the configured stack. |
| [ADR 0008](../adr/0008-pin-lakefs-source-media.md) | Register source and publication storages, create a task from a selected source ref, advance the branch and read/export the original frame again. Include manifest-backed reads and backup restoration. |
| [ADR 0009](../adr/0009-publish-yolo-per-source-image.md) | Export a task only when all contributing jobs are in completed acceptance. Export a mixed project and inspect skipped IDs. Reannotate a shared original and check that an unrelated external edit survives. Test blanks, a deletion and later restoration separately. |
| [ADR 0010](../adr/0010-confirm-publication-against-destination-history.md) | Exercise dirty and concurrently advanced branches, conflicting class or split edits, a failed image import and a lost merge acknowledgement. Retry the same UUID and compare the reported commit, label contents and prior version. |
| [ADR 0011](../adr/0011-package-cvat-for-kubernetes.md) | Build matching images using the deployment guide. Render the main chart and optional Nuclio chart, verify image selection, shared storage and stock analytics. Use the documented backup and rollback procedure in an isolated installation. |
| [ADR 0012](../adr/0012-isolate-the-acceptance-demo.md) | On a disposable named demo project run stand setup, fill and verify. Check both half-complete job states, then complete acceptance with a changed label, reopen the job and restart the watcher. Match the request and commit to the one-file label diff and stable physical image addresses. |

## Maintenance and open work

For a change to the publication path, run the focused Django tests first, then the live lakeFS REST scenarios, then the presenter workflow if the UI or watcher changed. Compare the reported commit, class map, split membership and physical image addresses before recording the result. For packaging changes follow the image and chart checks in the deployment guide. Record the revision and environment alongside any new evidence.

The publisher supports `unchanged`, but the watcher raises before recording that successful outcome. Restart and rearm after accepting **unchanged** annotations remain open in [issue #18](https://github.com/sv-vibe/mops-cvat/issues/18).

## Superseded records

| Historical entry point | Current authority |
| --- | --- |
| [0001-publish-yolo-labels-per-image.md](../adr/0001-publish-yolo-labels-per-image.md) | [ADR 0008](../adr/0008-pin-lakefs-source-media.md), [ADR 0009](../adr/0009-publish-yolo-per-source-image.md), [ADR 0010](../adr/0010-confirm-publication-against-destination-history.md) and the corresponding acceptance scenarios above. |
| [2026-11-28-lakefs-yolo-prototype-design.md](../superpowers/specs/2026-11-28-lakefs-yolo-prototype-design.md) | [ADR 0008](../adr/0008-pin-lakefs-source-media.md), [ADR 0009](../adr/0009-publish-yolo-per-source-image.md), [ADR 0010](../adr/0010-confirm-publication-against-destination-history.md) and the corresponding acceptance scenarios above. |
| [2026-11-28-lakefs-yolo-prototype.md](../superpowers/plans/2026-11-28-lakefs-yolo-prototype.md) | [ADR 0008](../adr/0008-pin-lakefs-source-media.md), [ADR 0009](../adr/0009-publish-yolo-per-source-image.md), [ADR 0010](../adr/0010-confirm-publication-against-destination-history.md) and the corresponding acceptance scenarios above. |
| [2026-11-28-compose-lakefs-demo.md](../superpowers/plans/2026-11-28-compose-lakefs-demo.md) | [ADR 0011](../adr/0011-package-cvat-for-kubernetes.md), [ADR 0012](../adr/0012-isolate-the-acceptance-demo.md) and the corresponding acceptance scenarios above. |

The [deployment rehearsal](../evidence/2026-11-28-deployment.md), [first publication rehearsal](../evidence/2026-11-28-lakefs-yolo-prototype.md), [initial Compose demo](../evidence/2026-11-28-compose-lakefs-demo.md) and [acceptance-triggered demo](../evidence/2026-11-29-compose-acceptance-export.md) retain their dates and observations.
