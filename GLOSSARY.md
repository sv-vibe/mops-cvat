# Deployment terminology

| Term | Meaning in mops-cvat |
| --- | --- |
| Fork tree | The checked-out CVAT v2.74.1 source, image build inputs, verification helper and Helm charts distributed together. |
| Stage tag | A local release marker such as `v2.74.1.1` for a revision of the packaging. The CVAT application version remains `2.74.1`. |
| Image tag | The registry tag selected at build time and supplied in the Helm values for the server and UI. The server, initializer and workers use the same server image. |
| Backend data volume | The persistent volume shared by the backend and data-processing workers. It contains uploaded media, keys and logs. PostgreSQL stores the corresponding CVAT objects and annotations. |
| Analytics | CVAT's stock event pipeline through Vector and ClickHouse, with dashboards served by Grafana. |
