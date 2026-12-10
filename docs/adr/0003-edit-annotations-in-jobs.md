# Use the job as the unit of annotation

Projects share labels across tasks, a task groups media and splits work into jobs, and a job gives an annotator a frame range, workflow stage and state. Editors use the core annotation model to load, edit, undo and save tags, shapes, tracks and audio intervals. This lets the 2D image/video, 3D point-cloud and audio workspaces offer different interactions while preserving the job's identity and annotation history within an editing session.

Implementation references include [resource model](../../cvat/apps/engine/models.py), [guides and workspace resources](../../cvat/apps/engine/urls.py), [object representations](../../cvat-core/src/annotations-objects), [editor workspaces](../../cvat-ui/src/components/annotation-page), [annotation modes and tools](../../site/content/en/docs/annotation).

Verification references include [job workflow](../../tests/python/rest_api/test_jobs.py), [editing cases](../../tests/cypress/e2e/actions_objects), [3D editing](../../tests/cypress/e2e/canvas3d_functionality), [audio editing](../../tests/cypress/e2e/audio_workspace).
