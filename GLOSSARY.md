# Deployment terminology

| Term | Meaning in mops-cvat |
| --- | --- |
| Fork tree | The checked-out CVAT v2.74.1 source, image build inputs, verification helper and Helm charts distributed together. |
| Stage tag | A local release marker such as `v2.74.1.1` for a revision of the packaging. The CVAT application version remains `2.74.1`. |
| Image tag | The registry tag selected at build time and supplied in the Helm values for the server and UI. The server, initializer and workers use the same server image. |
| Backend data volume | The persistent volume shared by the backend and data-processing workers. It contains uploaded media, keys and logs. PostgreSQL stores the corresponding CVAT objects and annotations. |
| Analytics | CVAT's stock event pipeline through Vector and ClickHouse, with dashboards served by Grafana. |

## Compose demo

**Demo stand** — The CVAT, lakeFS and object storage installation used to demonstrate publication and reannotation of a YOLO dataset.

**Site configuration** — The operator's choices of package sources and container image locations for building and running the demo stand in a particular environment.

## lakeFS dataset publication

**Working repository** — The lakeFS repository attached to CVAT for its working data. CVAT is its sole writer.

**Publication repository** — The lakeFS repository where dataset consumers read published versions and authorized tools can update annotations.

**Published dataset version** — The images, labels, class mapping and split membership visible together at a particular publication repository commit.

**Reannotation** — Revising labels for a source image already present in a dataset. The image retains its established dataset path across CVAT tasks.

**Dataset structure** — The class-ID mapping and the assignment of images to training and validation splits. CVAT owns these parts of the published dataset.

**Contributing job** — A job whose annotations the task exporter uses, including a job whose images currently have zero boxes.

**Publication snapshot** — The task eligibility, frame membership and annotations captured together by the export worker for one publication and its retries.

**Blank frame** — An included image with zero detection rows after successful YOLO conversion. Publishing it clears its label and retains its split membership.

**Deleted frame** — An image explicitly marked as deleted in CVAT. Each deletion removes its published image path, label path and split entry once per task and destination. Restoring the frame and deleting it again creates a new deletion.

**Publication eligibility** — A task has at least one contributing job and every contributing job currently has stage `acceptance` and state `completed`.
