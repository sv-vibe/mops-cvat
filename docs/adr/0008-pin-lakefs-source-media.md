# Pin lakeFS source media to a committed revision

Browsing a branch and reading its frames later can otherwise yield different media at the same path. A lakeFS source attachment resolves its ref to a commit and task data retains source identity for chunk reads, backups and later publication. A separate writable publication attachment names the destination branch so consumers can edit published labels without changing the source task.

Implementation references include [provider and roles](../../cvat/apps/engine/lakefs.py), [persisted source identity](../../cvat/apps/engine/models.py), [storage form](../../cvat-ui/src/components/create-cloud-storage-page/cloud-storage-form.tsx).

Verification references include [branch advance and backups](../../tests/python/rest_api/test_lakefs_storage.py), [provider cases](../../cvat/apps/engine/tests/test_lakefs_storage.py).
