# Publish YOLO labels per image

CVAT keeps its working data in a repository it alone writes. It publishes a plain-file YOLO dataset in a second lakeFS repository where other tools can edit labels. Both repositories can refer to the same durable original images.

The last successful publication that edits a given image determines its complete label file. Every included frame that successfully converts to zero detection rows requests removal of its published label file. This also covers frames whose CVAT annotations produce no YOLO boxes. An explicit frame deletion removes the published image path and split entry along with the label. The physical source image remains available to earlier versions. An unchanged nonempty frame preserves independent external edits. This lets a second CVAT task reannotate the original image at its established path and keeps each label write scoped to its image. Earlier committed label versions remain available in dataset history.

Publication runs from accepted CVAT tasks to the dataset repository. The export worker captures the stage and state of contributing jobs together with their annotations and reuses this snapshot on retries. An edit or upload is eligible while those jobs remain in completed acceptance. Project publication includes eligible tasks and reports the IDs of skipped tasks. A user can upload external labels through CVAT’s ordinary annotation import workflow. CVAT owns class IDs and split membership because a structural edit can change the interpretation of labels on many images. An external change to either pauses publication for reconciliation.

[Approved prototype design](../superpowers/specs/2026-11-28-lakefs-yolo-prototype-design.md)
