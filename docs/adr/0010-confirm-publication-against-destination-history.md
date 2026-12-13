# Confirm each publication against destination history

A worker can lose its response after a destination merge, or encounter an independent commit between reading and publishing. CVAT binds the publication UUID to the request, persists the captured operation and uses private branches, a merge guard and commit metadata to confirm one result against destination history. Before advancing the baseline it checks the prepared tree, reports structural changes for reconciliation, and returns the confirmed commit and skipped task IDs to the caller.

A task request fails when a contributing job remains outside completed acceptance. A project can publish its eligible tasks while reporting skipped IDs, and a project with no eligible tasks produces no commit. The first successful public merge can be recovered even when an independent writer has since advanced the branch.

Implementation references include [capture, merge and recovery](../../cvat/apps/dataset_manager/lakefs_publish.py), [publication state](../../cvat/apps/engine/migrations/0109_lakefs_yolo_publication.py), [client result](../../cvat-ui/src/utils/publication-result.ts).

Verification references include [lost-response recovery](../../cvat/apps/dataset_manager/tests/test_lakefs_publication_recovery.py), [simultaneous publications](../../tests/python/rest_api/test_lakefs_yolo_publication.py).

[Publication policy](../../cvat/apps/dataset_manager/lakefs_policy.py) plans imports, deletions and candidate writes from a captured snapshot and an inventory. It validates destination evidence before a split path is read. The adapter owns repository reads, byte comparisons, writes, transaction boundaries and cleanup. Recovery consumes the complete first-parent history back to the captured base, keeping the oldest valid confirmation even when a later commit copied its metadata.

Run [policy tests](../../cvat/apps/dataset_manager/tests/test_lakefs_policy.py) with PyYAML installed using `python -m unittest cvat.apps.dataset_manager.tests.test_lakefs_policy cvat.apps.dataset_manager.tests.test_lakefs_yolo`. These tests use no database or lakeFS service.
