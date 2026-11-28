# Publish YOLO labels per image

CVAT keeps its working data in a repository it alone writes. It publishes a plain-file YOLO dataset in a second lakeFS repository where other tools can edit labels. Both repositories can refer to the same durable original images.

The last successful publication that edits a given image determines its complete label file. Publishing edits to a different image preserves that file. This lets a second CVAT task reannotate the original image at its established path and lets external edits to other images survive a CVAT export. Earlier committed label versions remain available in dataset history.

Publication runs from accepted CVAT tasks to the dataset repository. Eligibility follows the current stage and state of the jobs supplying the exported annotations. An edit or upload is eligible while those jobs remain in completed acceptance. Project publication includes eligible tasks and reports the IDs of skipped tasks. A user can upload external labels through CVAT’s ordinary annotation import workflow. CVAT owns class IDs and split membership because a structural edit can change the interpretation of labels on many images. An external change to either pauses publication for reconciliation.

[Approved prototype design](../superpowers/specs/2026-11-28-lakefs-yolo-prototype-design.md)
