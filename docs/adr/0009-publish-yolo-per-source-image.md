# Publish YOLO changes by stable source image

An accepted task can reannotate an image whose label another tool may also have edited. The export worker captures eligibility, frame membership and converted labels together and reuses that snapshot on retry. It updates plain YOLO files by source-relative image identity, sharing durable originals and reserving class IDs and split membership for CVAT so independent edits to unchanged nonempty labels survive.

A contributing job with no boxes still counts toward eligibility. An included blank frame clears its label on each new publication and retains its image and split entry. Each explicit deletion removes all three once per task, destination and deletion generation, allowing another task to restore the image. Existing class IDs or split structure changed outside CVAT require reconciliation.

Implementation references include [frame conversion and planning](../../cvat/apps/dataset_manager/lakefs_yolo.py), [capture and inventory reconciliation](../../cvat/apps/dataset_manager/lakefs_publish.py), [export and target selection](../../cvat-ui/src/components/export-dataset/export-dataset-modal.tsx).

Verification references include [per-frame planner](../../cvat/apps/dataset_manager/tests/test_lakefs_yolo.py), [acceptance, conflicts and deletion generations](../../tests/python/rest_api/test_lakefs_yolo_publication.py).
