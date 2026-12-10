# Queue media processing and dataset transfers

Uploads, mounted files, remote URLs and cloud attachments have different I/O costs and lifetimes. Task creation prepares media for frame and chunk access, while import, export and backup operations use background requests where clients can retrieve status and results. Dataset converters exchange labeled examples in a chosen format, whereas a backup carries the CVAT resource state needed for restoration.

Implementation references include [ingestion](../../cvat/apps/engine/task.py), [media access](../../cvat/apps/engine/media_io), [cloud providers](../../cvat/apps/engine/cloud_provider.py), [format registry](../../cvat/apps/dataset_manager/formats/registry.py), [backup and restore](../../cvat/apps/engine/backup.py), [request monitoring](../../cvat-ui/src/components/requests-page).

Verification references include [media ingestion](../../tests/python/rest_api/test_task_data.py), [resumable upload](../../tests/python/rest_api/test_tus_uploads.py), [format conversions](../../cvat/apps/dataset_manager/tests/test_formats.py), [resource transfers](../../tests/python/rest_api/test_resource_import_export.py), [request API](../../tests/python/rest_api/test_requests.py).
