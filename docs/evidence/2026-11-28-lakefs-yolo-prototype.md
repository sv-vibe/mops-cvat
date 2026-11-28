# lakeFS YOLO prototype verification, 2026-11-28

The implementation started at `feef09a48`. The live tests used lakeFS 1.50.0, MinIO and a separate local CVAT stack with PostgreSQL, RQ, two export workers and the working tree mounted into the server and workers. The lakeFS image digest was `sha256:a2827a65f54381075c03b0e6e029d4d27fa74e1b4ee23374527be7d248728776`. The test used MinIO `RELEASE.2024-12-18T13-15-44Z` through the test image override after the registry refused the older test image.

## Storage and publication

The first live source-registration test returned HTTP 400 for the unknown `LAKEFS` provider before implementation. The final runs used the regenerated Python SDK for task creation, annotation upload and plain-file export. The combined REST run passed all 20 cases in 210.86 seconds. It emitted upstream dateutil and botocore UTC deprecation warnings. The commands below target a seeded test stack.

```sh
sh cvat-sdk/gen/generate.sh
PYTHONPATH="$PWD/cvat-sdk" pytest --no-services -q \
  tests/python/rest_api/test_lakefs_storage.py \
  tests/python/rest_api/test_lakefs_yolo_publication.py
```

| Scenario | Observed result |
| --- | --- |
| Branch advances after selection | Direct and manifest-backed reads returned the pinned JPEG. Staged-only names were rejected. Full and lightweight backups preserved the selected source. |
| Reannotation with an independent label edit | The published tree loaded through the YOLO importer, retained the external edit and had one split entry per original. Both repositories reported the same physical object addresses. The previous commit and images remained readable after deleting the CVAT task. |
| Empty detections and explicit deletions | An included blank or tag-only frame cleared its label. A completed retry preserved later external boxes. A fresh blank cleared them. Deletions removed image, label and split membership once per task and destination. Restoration and a second deletion retained their ordering. |
| Eligibility and project selection | Eight accepted tasks published together. Two unfinished tasks appeared in the request result. An all-skipped project produced no commit. Comparison replicas did not block acceptance. An unfinished contributing ground-truth job blocked it, and a validation placeholder did not clear or remove the real frame. |
| Concurrent changes and failures | Concurrent exports to the same and different labels retained version history. An external class or split edit stopped publication. A failed original import and a dirty destination left the public tree intact. Retry used the captured task state. |
| Existing dataset and request options | A compatible populated root was adopted. Incompatible metadata, filename collisions, mismatched token reuse and unsupported export options failed. Local and lakeFS archive exports still produced ZIP files. |

An additional live fault test interrupted the worker after the first private upload, then dropped the successful public merge response on retry. An external writer committed new boxes before the next retry. The worker recovered the original merge commit, preserved the newer boxes and kept the previous label readable. A converter exception over a populated dataset left its head intact. Reopening the job before the next capture prevented publication.

## Regression and frontend checks

The focused Django run discovered 36 tests. It passed 31 and skipped five existing format cases. Schema generation reported zero errors and one distinct warning about the unrelated growth view. The core and UI type checks passed. The production webpack build completed with two bundle-size warnings.

The existing cloud-storage REST module passed all 52 tests. The task and project regression selection passed 67 tests with 324 deselected.

```sh
pytest tests/python/rest_api/test_cloud_storages.py
pytest tests/python/rest_api/test_tasks.py tests/python/rest_api/test_projects.py \
  -k 'backup or yolo or cloud_storage'
python -m django test --settings cvat.settings.testing \
  cvat.apps.dataset_manager.tests.test_formats \
  cvat.apps.dataset_manager.tests.test_lakefs_yolo \
  cvat.apps.dataset_manager.tests.test_lakefs_publication_recovery \
  cvat.apps.engine.tests.test_lakefs_storage
yarn workspace cvat-core type-check
node_modules/.bin/tsc --noEmit -p cvat-ui/tsconfig.json
yarn workspace cvat-ui build
```

Chromium registered both lakeFS storages through the built UI against the live CVAT API. The source form displayed the pinned commit. A task created and accepted through the API was published from the export modal using its default target. The request history and lakeFS agreed on commit `9d47c0103dedab1a42bdb454f790e03eca28f1e962b4725f0fc2b709879afeb2`. The two images retained their source-relative paths, original bytes and physical addresses, and both YOLO labels and split entries were present. The temporary test repositories were removed after verification.

A second Chromium pass exercised the built UI with intercepted API responses. It covered storage registration, the pinned source commit, default and explicit publication targets, a lost submission response, a deliberate second export, and skipped-task reporting in notifications and request history. A separate smoke test with the final regenerated SDK passed the task creation, export, upload and reannotation workflow.
