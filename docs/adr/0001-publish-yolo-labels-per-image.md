# Publish YOLO labels per image

CVAT keeps its working data in a repository it alone writes. It publishes a plain-file YOLO dataset in a second lakeFS repository where other tools can edit labels. Both repositories can refer to the same durable original images.

The last successful publication that edits a given image determines its complete label file. Publishing edits to a different image preserves that file. This lets a second CVAT task reannotate the original image at its established path and lets external edits to other images survive a CVAT export. Earlier committed label versions remain available in dataset history.

[Approved prototype design](../superpowers/specs/2026-11-28-lakefs-yolo-prototype-design.md)
