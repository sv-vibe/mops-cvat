# CVAT 2.74.1 deployment verification, 2026-11-28

The upstream tag resolved to `f1a0bcf81851cf2e917348aabdfc197f40fa8b29`. The deployment reference was true-cvat release `987ee8d6342cdcfca4d191286269e1f5ac1344bc`. Git comparison found no differences in the application, canvas, SDK, CLI, server entrypoints, policies, migrations, package locks or stock event definitions.

## Images

Both builds used the public defaults. A second server build from a tracked nested directory in a separate repository with no upstream tags passed the same checks. The UI also built with an explicit npm registry URL. The registry override used the public npm endpoint.

| Local reference | Docker image ID after archive reload |
| --- | --- |
| `mops-cvat/server:v2.74.1-5315a2c5` | `sha256:dc69b949208c47237047fce5d1d4acb474f20ca20a1c2f3630562e472cf5ed42` |
| `mops-cvat/ui:v2.74.1-5315a2c5` | `sha256:43c7adeb27e9ffb68bb71315aacc071f0213f41970b7f9f4d8106903ba87e3b2` |

Archive checksums (SHA-256):

```text
b6d5edb84efc376e8e4dfb46d29a83d7157a2ca782635b9e82d990a5b78cff91  mops-cvat-server-v2.74.1-5315a2c5.tar.gz
9aa8e513ab8d75005619b0ce883df443b936646c6c2ce18dbeb6d13a3cdb2316  mops-cvat-ui-v2.74.1-5315a2c5.tar.gz
```

The tag suffix identifies the commit containing both Docker recipes and their product sources. The server gate checked the stock OPA rules, Django startup with analytics enabled and disabled, migrations and shared libraries. PyAV, Datumaro, lxml and xmlsec loaded. lxml and xmlsec reported the same libxml2 version. The UI image passed nginx configuration validation and contained the upstream favicon byte-for-byte.

## Helm

Helm lint, package and template ran against vendored chart dependencies with no repository downloads. Rendering covered analytics enabled and disabled, bundled and external databases, the separate Nuclio dashboard, ingress, TLS, image guards, PVCs and worker commands. A regression check covered the bundled PostgreSQL and Redis helper-name collision when ClickHouse was disabled. Additional renders verified the Redis host override and Sentinel fallback, PostgreSQL custom credentials and port, and the optional initializer.

## Kubernetes and browser

The local test used a dedicated namespace, namespace quota, a single-node storage class, a loopback proxy and a worker serving multiple queues. The first Helm revision used the published CVAT 2.74.1 images. It created two tasks with uploaded media and saved rectangle annotations. An upgrade deployed the locally built server and UI. All five PVCs retained their UIDs and bound volumes. Both tasks reopened and exported with their original media and saved annotations.

A Chromium session signed in, followed the stock tasks interface, observed the original Analytics link to Grafana and loaded a saved rectangle on the annotation canvas. No Team Analytics client request occurred. The custom settings and status endpoints returned HTTP 404. An ordinary user created an organization. The running policy engine denied an unassigned organization worker access to an issue and comment that an administrator could read.

The test queried a CVAT event through the Grafana ClickHouse datasource and the CVAT event export. A later query found the pre-upgrade event as well as a newly emitted event. The test captured a PostgreSQL dump, backend-volume archive and ClickHouse event backup before the upgrade.

Helm rollback restored the first revision's image references and initializer. The five claims and volumes retained their identities. Both task exports still contained the expected media and annotations, and Grafana could query events from before and after the rollback.

A second, fresh namespace installed the local images directly from the commit-suffixed tags with the backend and frontend tag guards enabled. The revision 1 initializer completed against empty storage and five new PVCs bound. Administrator sign-in, task upload, annotation, media-bearing export, ordinary-user organization creation, issue and comment permissions, and stock Grafana event queries passed on this installation.

## Nuclio

The default Nuclio release installed with no site values in a disposable Kubernetes 1.34.0 cluster. The controller and dashboard became ready and the dashboard service exposed port 8070. A pod using the published CVAT v2.74.1 server image and the CVAT chart's serverless environment called the application's `LambdaGateway.list()` against the dashboard and received an empty function list. The test stopped at service discovery. Model build and execution were outside this run.

The initial install caught a dependency on a site-specific PriorityClass. The corrected chart uses the cluster default. Rendering also verified that an explicit priority class reaches both pod templates. The isolated cluster was removed after the test.

## Coverage limits

The live CVAT tests used local images and single-node storage. Offline chart rendering and a tag-free vendored checkout exercised the packaging interfaces. The private downstream pipeline, registry, package mirrors, production ingress and multi-node ReadWriteMany storage were outside this environment.
