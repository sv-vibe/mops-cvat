# Deploy mops-cvat on Kubernetes

Start a fresh CVAT v2.74.1 installation with its own PostgreSQL database and backend data volume. Subsequent packaging revisions use the same Helm release, namespace, database and PVC. The commands below run from the repository root. Supply the namespace, registry, storage classes, ingress host and secrets for the target environment in your deployment repository.

The upstream baseline is [CVAT v2.74.1](https://github.com/cvat-ai/cvat/tree/v2.74.1). For development, clone the published fork branch:

```bash
git clone --branch develop https://github.com/sv-vibe/mops-cvat.git
cd mops-cvat
```

The fork has yet to publish its first production tag. The owner selects a published `develop` revision and approves the release cut. Maintainers put that revision's tree on `release`, exclude `local/`, verify the tree against the selected commit, then publish the release branch and an annotated stage tag together. After the first cut, use the owner-approved tag from the release announcement for both images:

```bash
git fetch origin --tags
git tag --list 'v2.74.1.*'
: "${STAGE:?Set STAGE to the approved annotated release tag}"
test "$(git cat-file -t "refs/tags/$STAGE")" = tag && git switch --detach "refs/tags/$STAGE"
```

## Build and transfer

The build host needs a Git checkout, Bash, GNU tar, gzip, sha256sum, Python 3 and Docker with BuildKit. The installer needs Helm 3 and kubectl. Build both images from the same release commit and keep the tag immutable in the registry.

```bash
export REGISTRY=registry.example.com
export TAG="v2.74.1-$(git rev-parse --short=8 HEAD)"
IMAGE="$REGISTRY/mops-cvat/server:$TAG" SAVE=1 ./build-server.sh
IMAGE="$REGISTRY/mops-cvat/ui:$TAG" SAVE=1 ./build-ui.sh
```

The scripts build locally. With `SAVE=1` they also write gzip-compressed Docker archives in the repository root, replacing each slash and colon in the image reference with a hyphen. Transfer both archives to a host with registry access, then load and publish them there.

```bash
docker load -i "${REGISTRY//[:\/]/-}-mops-cvat-server-$TAG.tar.gz"
docker load -i "${REGISTRY//[:\/]/-}-mops-cvat-ui-$TAG.tar.gz"
docker push "$REGISTRY/mops-cvat/server:$TAG"
docker push "$REGISTRY/mops-cvat/ui:$TAG"
```

| Build | Environment inputs |
| --- | --- |
| Both | `IMAGE` selects the output reference. `SAVE=1` also writes the archive. |
| Server | `BASE_IMAGE`, `RUST_IMAGE`, `GOLANG_IMAGE` select the bases. `APT_REMOTE`, `APT_SECURITY_REMOTE`, `PIP_INDEX`, `GO_PROXY`, `CARGO_INDEX`, `GITHUB_PROXY` select mirrors. `MAKE_JOBS` controls compilation parallelism. |
| UI | `NODE_IMAGE` selects the build base, `NGINX_IMAGE` the runtime base, and `NPM_REGISTRY` the npm, Corepack and Yarn registry. |

Unset overrides select the public defaults. Use a Debian Bookworm Python 3.12 base for the server. A package mirror must provide the pinned versions in this checkout. The GitHub mirror must serve the original archive bytes at the corresponding paths. Keep credentials and environment-specific endpoints in operational configuration.

When vendoring into a separate Git repository, copy the two build scripts, `Dockerfile`, `Dockerfile.server`, `Dockerfile.ui`, both Docker ignore files and the image verification helper under `verify/`. Track `cvat/`, `components/`, `backend_entrypoint.d/`, `supervisord/`, `utils/`, `backend_entrypoint.sh`, `manage.py`, `rqscheduler.py` and `wait_for_deps.sh`. Include `.yarnrc.yml`, `package.json`, `yarn.lock` and the five workspaces `cvat-data/`, `cvat-core/`, `cvat-canvas/`, `cvat-canvas3d/` and `cvat-ui/`, including its tracked favicon. Ship both chart directories in full, including the CVAT chart lock and dependency archives. Include `docs/` and the [glossary](../GLOSSARY.md) with the build inputs. The server script compares the stock Dockerfile checksum with the version its port implements.

## Production values

Start from the [chart values](../helm-chart/values.yaml). Set the two image repositories and tags explicitly. The following fragment shows the shape of the settings. Replace the example registry and commit suffix with the actual build references.

```yaml
cvat:
  backend:
    image: registry.example.com/mops-cvat/server
    tag: v2.74.1-01234567
  frontend:
    image: registry.example.com/mops-cvat/ui
    tag: v2.74.1-01234567
imageTagsGuard:
  enabled: true
  components: [backend, frontend]
```

- Provide a storage class supporting the backend claim's configured access mode, ReadWriteMany by default. The server and workers share uploaded media. Configure storage for PostgreSQL, Redis, kvrocks and ClickHouse where enabled. An external PostgreSQL instance can host the dedicated CVAT database. For a custom bundled Redis service name set `cvat.backend.redisInmemHostOverride`. External Redis uses `redis.external.host` with `redis.enabled: false`.
- Use site credentials for PostgreSQL, Redis, kvrocks and ClickHouse. Keep the CVAT and ClickHouse credentials in agreement. For a private registry configure the chart's `imagePullSecrets`, the subcharts' `global.imagePullSecrets` and Vector's `vector.image.pullSecrets` as applicable.
- Set ingress hostname, class, TLS and the associated secret. The chart supports `ingress.redirectPaths` and creating a TLS secret through `ingress.tlsSecret.create`. Set `cvat.backend.runAsUser`, `runAsGroup` and `permissionFix.commandOverride` if required by the volume. The permission init container uses the common backend mounts and the extra mounts of its own server or worker. Preserve `cvat.opa.serviceName` and `cvat.kvrocks.defaultStorage.pvcTierLabel` when your environment relies on specific names or labels.
- Stock analytics uses Vector, ClickHouse and Grafana. When using a custom Vector service port, direct that service port to container port 8282. For a deployment without analytics, set both `analytics.enabled` and `clickhouse.enabled` to false. With analytics enabled, provision the Grafana ClickHouse datasource plugin from a reachable location, set `grafana.grafana.ini.server.root_url` to the public URL ending in `/analytics` (the YAML key under `grafana` is literally `grafana.ini`), protect the Grafana ingress with authentication, and verify anonymous visitors cannot open it. If using the chart's ClickHouse bootstrap Secret, point `clickhouse.initdbScriptsSecret` at `analytics.clickhouseInit.secretName`.
- Mirror each image used by the rendered release, including init containers, workers and subcharts. Locked dependency archives in `helm-chart/charts/` allow Helm to render and install the chart offline. A closed network still needs its internal image registry and any configured plugin downloads.

## lakeFS publication for YOLO image datasets

Store the original images in immutable external S3 storage. Retain them for as long as either lakeFS repository has a version that refers to them. Configure the export workers' `CVAT_LAKEFS_ORIGINALS_PREFIXES` with the comma-separated S3 URI prefixes approved for this purpose. The working and publication repositories each need a separate managed storage namespace. If the working repository uses a separate lakeFS server, add its HTTP(S) origin to `CVAT_LAKEFS_SOURCE_ENDPOINTS` on the export workers. Configure the deployment's outbound proxy to allow the lakeFS REST API and S3 gateway from the CVAT server and workers.

Register a **source** lakeFS cloud storage in CVAT and select the working repository, ref and optional root. Registration resolves the ref to a commit displayed in the form. Tasks read images from that commit. Register a second storage with the **publication** role, a writable branch in the publication repository and a dataset root. The export credentials need read access to the dataset and history, permission to import the approved originals, and permission to create, merge and delete temporary branches.

Enable lakeFS Actions and Lua pre-merge hooks on the publication server. CVAT installs the repository action `_lakefs_actions/cvat-yolo-publish.yaml` with the first dataset update. Reserve this path and the `cvat-*` temporary branches for CVAT. The action checks the expected destination commit on CVAT merges. CVAT tests it on a temporary branch before merging publicly. A dirty destination remains pending until its writer commits or discards the staged changes.

For a task or project, choose **Ultralytics YOLO Detection 1.0**, include images, select the publication target and select **Publish as individual YOLO files**. Eligible tasks have at least one contributing job and every contributing job has completed acceptance. The request result includes the published commit and any skipped task IDs. External label corrections can be uploaded to a reannotation task using the existing annotation importer. A fresh export clears each included image with no converted detections. For API clients, submit `layout=files` with a new `publication_id` UUID per deliberate export and reuse it for retries.

## First install

```bash
export NAMESPACE=mops-cvat RELEASE=cvat
helm lint ./helm-chart -f values.prod.yaml
helm template "$RELEASE" ./helm-chart -n "$NAMESPACE" -f values.prod.yaml
helm upgrade --install "$RELEASE" ./helm-chart --create-namespace \
  -n "$NAMESPACE" -f values.prod.yaml
kubectl wait -n "$NAMESPACE" --for=condition=complete \
  "job/$RELEASE-backend-initializer-r1" --timeout=30m
kubectl rollout status -n "$NAMESPACE" "deployment/$RELEASE-backend-server"
kubectl exec -it -n "$NAMESPACE" "deployment/$RELEASE-backend-server" \
  -c cvat-backend -- python manage.py createsuperuser
```

For automatic annotation, install the [Nuclio chart](../helm-chart-nuclio/values.yaml) as a separate release in the CVAT namespace. Set its registries in its own values file. To use a site-defined scheduling priority, set `controller.priorityClassName` and `dashboard.priorityClassName` to an existing cluster PriorityClass. For a release named `nuclio`, set `nuclio.enabled: true` and `nuclio.dashboard.host: nuclio-dashboard` in the CVAT values. Where Nuclio CRDs are already managed centrally, coordinate their ownership and set `crd.create: false` on this install.

```bash
helm upgrade --install nuclio ./helm-chart-nuclio \
  -n "$NAMESPACE" -f nuclio.values.prod.yaml
```

Sign in through the site ingress. Upload a small task, save an annotation, reopen the job and export the annotations. With analytics enabled, confirm a stock event appears in the provisioned Grafana datasource. Use the same checks after a rollout.

## Upgrade and rollback

1. Let imports and exports finish. Record the current revision with `helm history`, retain the deployed values and old images, and take a consistent backup of PostgreSQL and the whole backend data volume. With stock analytics enabled, also back up the ClickHouse events database. Protect stored values and rendered manifests as secrets.
2. Build and transfer the new 2.74.1 packaging revision. Set both image tags in the site values. Compare `helm template` with the deployed manifest, paying particular attention to claim names, selectors, mounts and image references.
3. Run `helm upgrade "$RELEASE" ./helm-chart -n "$NAMESPACE" -f values.prod.yaml`. Read the new revision from `helm history` and wait for `$RELEASE-backend-initializer-r<revision>` and the backend rollout. Reopen the same task, inspect its media, and export its saved annotations.
4. To return to a previous packaging revision, run `helm rollback "$RELEASE" <previous-revision> -n "$NAMESPACE"`. Wait for that revision's initializer and the server rollout. Check the running image tags and repeat the task and persistence checks.
5. Helm restores the previous manifests and image references. Database migrations and stored files persist. If data recovery is required, stop writes, restore the matching PostgreSQL dump and data-volume backup with the site's backup tools, restore ClickHouse events if affected, then restart and verify the release. A switch from a newer CVAT database to 2.74.1 requires a separate migration assessment.
