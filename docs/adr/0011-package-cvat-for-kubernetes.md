# Package a matched server, UI and chart set for Kubernetes

Operators build the server and UI from the same fork revision, select public or mirrored dependencies through explicit inputs and can transfer the built images as archives. Kubernetes runs the initializer, server and workers from the server image and retains a shared data volume alongside PostgreSQL. Packaging revisions keep CVAT's upstream version and carry their own image and stage tags so an installer can identify and roll back a matching set.

Implementation references include [server build](../../build-server.sh), [UI build](../../build-ui.sh), [CVAT chart](../../helm-chart), [Nuclio chart](../../helm-chart-nuclio).

Verification references include [in-image policy check](../../verify/policy_bundle.sh), [configuration and rollback](../../docs/deployment.md), [packaging evidence](../../docs/evidence/2026-11-28-deployment.md).
