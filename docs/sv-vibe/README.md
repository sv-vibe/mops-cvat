# mops-cvat

**English** · [Русский](./README.ru.md) · [Latviešu](./README.lv.md)

Build the server and UI from the same checkout. Run these commands from the repository root with Git and Docker BuildKit installed.

```bash
tag="v2.74.1-$(git rev-parse --short=8 HEAD)"
IMAGE="mops-cvat/server:$tag" ./build-server.sh
IMAGE="mops-cvat/ui:$tag" ./build-ui.sh
```

For Kubernetes, publish both images to a registry accessible to the cluster. Set their references in the Helm values for [helm-chart](../../helm-chart/). [Deployment and rollback (Russian)](../deployment.md)

## Publish a correction to lakeFS

Use a local Linux/amd64 machine with Docker Compose v2, Python 3.9+ and ports 18741 and 18742 free. This starts an isolated demo.

```bash
cd demo
./stand.sh build
./stand.sh preflight
./stand.sh up
./fill.sh
```

1. Open the Acceptance link printed by `fill.sh`. Sign in as `presenter` (local credentials — `./stand.sh credentials`).
2. **Harbor reannotation → Job → Stage → acceptance → State → completed**. The demo publishes the saved correction automatically.
3. Wait for **Requests → Finished**. Compare both commits in **lakeFS → training → Commits**.
4. `./verify.sh` prints both commit IDs and the two versions of the truck coordinates.

[Demo troubleshooting (Russian)](../../demo/README.md)
