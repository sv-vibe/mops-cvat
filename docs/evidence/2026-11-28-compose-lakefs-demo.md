# Compose demo rehearsal, 2026-11-28

## Browser publication on the shared Linux daemon

The rehearsal used CVAT product commit `da6c73037bd688c54484c6952f88217a596072d5`. The checkout initially pointed at `e597005f115d75609b70c5dcd2b23135388fb90e`, which added the plan on top of that product commit. The local Docker Desktop engine ran Linux/amd64, version 29.9.3, with Compose 5.7.1, 32 logical CPUs and 102 GiB allocated. These are observed resources. The run did not establish minimum resource requirements.

The project was `cvat-demo-rehearsal-1128`. Its PostgreSQL, Redis, Kvrocks, CVAT data/keys/logs, lakeFS metadata, MinIO objects and fill state had dedicated named volumes. The first server and UI builds used the fork checkout in the ordinary builders. The oldest CVAT images already in the daemon lacked publication support. The server built in 85 seconds using existing base, dependency and compiler caches. Both output images passed through the real Compose service entrypoints. A subsequent public-default `demo/stand.sh build` also completed both builders, including their normal verification. The server took 736 seconds on that run. Both builds used the shared daemon with public network access.

```sh
IMAGE=mops-demo/server:da6c730 ./build-server.sh
IMAGE=mops-demo/ui:da6c730 ./build-ui.sh
demo/stand.sh build
demo/stand.sh preflight
demo/stand.sh images
demo/stand.sh up
demo/fill.sh
# Resize the existing box, Save, acceptance/completed, Export task dataset.
demo/verify.sh
demo/fill.sh
demo/stand.sh down
demo/stand.sh up
demo/verify.sh
```

From empty project volumes, startup took 79.61 seconds. After the first account was created, a full successful fill took 51.33 seconds. The source and destination attachments were registered through CVAT and task creation read both JPEGs through Smokescreen. The fill imported one published YOLO rectangle into the second task. Chromium opened the printed job, expanded its top-left corner, saved, set the job to acceptance/completed and submitted the task export with images and individual files enabled. The CVAT request finished. Both commit detail pages opened in lakeFS and its object diff displayed the following change.

```text
36956d89cf2675b2eecf5ac4f360bda3c9f9a9c7a101f22e0b2364bf2f657f69
99f9cc10dee3d1127f704612d05c949619a353f31139c6fa1b9a7c04f6669e54
labels/train/yard/truck.txt
- 0 0.508333 0.593333 0.516667 0.386667
+ 0 0.475000 0.582667 0.583333 0.408000
```

The boat label, train and validation lists and class map remained byte-identical. For both images the source commit and both published commits resolved to the original MinIO bytes and the same `s3://originals/immutable/<relative path>`. The verified truck address was `s3://originals/immutable/yard/truck.jpg`. Repeating fill after the edit took 13.73 seconds and returned the same job and baseline. Restart with retained volumes took 44.31 seconds and the verifier printed the same two commits.

The original presentation embedded the corresponding screens from the closed source-image rehearsal documented below. The editable PPTX passed Office XML validation and includes five nonempty Russian notes pages. LibreOffice Impress opened the file in a container with networking disabled and exported its five slides directly to PDF. All five PDF pages were rendered and inspected. The extracted text bounds lie within each page.

## Reset, interrupted fill and the prebuilt path

`demo/stand.sh reset cvat-demo-rehearsal-1128` removed the named project's volumes. A separate temporary site file selected the following locally cached runtime images by digest, with `CLOSED_SITE=1` and an allowlist containing docker.io and quay.io. No package source, CA or build credential was configured in that file. All nine digest references resolved locally. This path made no registry pull necessary.

| Runtime image | Digest, SHA-256 |
| --- | --- |
| `mops-demo/server` | `35130bf8d5af773c171f4ac128c22be1cdae9626b30c2575dddff4c445e89419` |
| `mops-demo/ui` | `1b8e9ea4df07167b165a0ea1713df7a4a69a5e49e6f8f10e15a5957e6aefc2c6` |
| `postgres` | `fe0737ba566a2c5b2a28f34433c0a423261900ec17b9bf7ad115e1aae7e57f1b` |
| `redis` | `1a34bdba051ecd8a58ec8a3cc460acef697a1605e918149cc53d920673c1a0a7` |
| `apache/kvrocks` | `0192707bd335ad546d8ec7826b1553b674fff27d6cea4195e22c0f1adbdbea40` |
| `openpolicyagent/opa` | `b1400dba9c2356292d8229cbceddcd95158c7d2a8e1f53947ae3bd8e70478b61` |
| `traefik` | `31267173a15b4944e797a76ffd9c419707c8d8b32fe5b610f80cd0cfa05f372d` |
| `treeverse/lakefs` | `a2827a65f54381075c03b0e6e029d4d27fa74e1b4ee23374527be7d248728776` |
| `quay.io/minio/minio` | `1dce27c494a16bae114774f1cec295493f3613142713130c2d22dd5696be6ad3` |

```sh
export DEMO_ENV_FILE=/tmp/compose-lake-runtime.env
demo/stand.sh preflight
demo/stand.sh up
demo/fill.sh
# A separate process killed only the one-off client after baseline_token was saved.
demo/fill.sh
# Repeat the edit and export in Chromium.
demo/verify.sh
demo/fill.sh
demo/verify.sh
demo/stand.sh down
```

The interrupted client exited 137. The next fill used the stored publication UUID and completed in 20.11 seconds. Chromium repeated the full resize, save, acceptance and export sequence. The verifier checked the publication IDs in both lakeFS commit metadata records against CVAT, requested a two-dot diff, found exactly one changed path and checked the original bytes and physical addresses again. Repeating fill after that second edit preserved both results.

```text
e8e814698d60d142fba723ec56b9330c30c6607cfc35ac2dca121c3e8017960f
2e858fc80c74e931a5f22024419e9ceef7c9c091de86c0e15eec66a073e95179
labels/train/yard/truck.txt
- 0 0.508333 0.593333 0.516667 0.386667
+ 0 0.474417 0.582667 0.584500 0.408000
```

## Network observations and failure checks

The local runtime's services and one-off client shared a Docker internal bridge. Traefik alone also joined an ordinary ingress bridge and exposed the two loopback ports. CVAT and its worker logged Smokescreen connections to the internal lakeFS service on port 8000. The first unmodified UI made a browser request to Google Fonts. The shipped Traefik rules constrain CVAT styles, fonts and connections to local assets. The lakeFS setup screen originally required an email. The shipped setup disables email subscription, usage reporting and statistics. lakeFS 1.50 periodically checks security advisories even when its version checker is off. The mounted config sets an empty audit URL, which produced the expected missing-URL log without an outbound audit request.

For the configuration rejection test, the temporary site file contained `CLOSED_SITE=1`, a single allowed test host, an empty `PIP_INDEX` and `APT_REMOTE=https://miirror.example/debian`. The command below exited 1 and listed both the missing index and the mistyped host, along with all other unapproved default hosts. The process-tree trace showed exit and signal records only, with zero network system calls.

```sh
DEMO_ENV_FILE=/tmp/compose-lake-invalid.env strace -f -e trace=network \
  -o /tmp/compose-lake-final.trace demo/stand.sh build
```

The local Docker host and the ingress bridge retained public reachability. The local functional runs therefore establish neither host-wide egress isolation nor cold mirror completeness.

## Presenter handoff

A separate project, `cvat-demo-presentation`, used the images from the site-configured public build. Its initial startup took 60.99 seconds and fresh fill took 54.94 seconds. The prepared task and job are both ID 2. Live API reads returned `Harbor reannotation`, stage `annotation`, state `new` and a single rectangle with pixel coordinates `[150, 150, 460, 295]`.

The browser handoff uses [CVAT job 2](http://localhost:18741/tasks/2/jobs/2) and [the prepared lakeFS baseline](http://localhost:18742/repositories/training/commits/e09b21df8eeef78d9a6c4e808342ab34e22feaa58b951945e660763737fd4f70). The local mode-0600 credential file is `demo/.local/cvat-demo-presentation/credentials.json`. The stopped rehearsal project's retained volumes hold its own separate history.

The initially tested role shared the MinIO bootstrap identity. A throwaway-bucket probe showed that local MinIO root could overwrite an object even under a bucket deny policy. The shipped stand instead provisions a separate lakeFS blockstore identity. Using its actual credentials, GetObject read the original truck JPEG and attempts to put or delete a probe key under `originals/immutable/` returned `AccessDenied`. The administrator can manage the bucket. Re-running `stand.sh up` reapplied the policy successfully, and fill retained the prepared task and baseline.

A further fresh nine-digest startup tested the restricted blockstore from repository creation through the second publication. Startup took 66.45 seconds and fill took 44.36 seconds. Chromium published `ba5767784c4d6d336599868fd18a37279b08a0419b346e28bb8f1abc62fda89d` over `7be7fb3eda88a5d7fbb1f02df5cdd7f98cac13196eb8a1418085d2a1c2b31a7f`. The complete diff and physical-address verifier passed.

## Final public-default build

The shipped Dockerfiles at `71070efddf84491967306056409d1015d5fa65d9` passed `demo/stand.sh build` together in 688.88 seconds with the shared daemon and existing caches. The server's checks ran with networking disabled and its result was `sha256:234cee515282941e79d5ceb7e93ef56427c93af64f35319cf932dc026b884e72`. Webpack compiled with a disabled build-step network after the immutable Yarn install. Its UI image was `sha256:59cdb0875447d8b5e3acef3a536ee5bf3dcf13fd70b3ec421a62d4986cecd276`.

With those exact images and fresh volumes, startup took 102.31 seconds and fill took 62.91 seconds. The real browser export and verifier passed for `df81b1aa6891581ec83fbde6fff4a9cef30f60fafd38718997e92565987b2782` → `6dc5375b39778d97f56528d0623f8e7e49c8034f0896738336d212c6f8cf7c21`. After publication, a further saved CVAT edit moved the left edge to 112.3 pixels. Repeating fill left the unpublished rectangle's four coordinates identical, including the new left edge. The presenter project was then restarted on these images with its original editable baseline. The UI container was recreated explicitly. Docker inspection confirmed both running image IDs, the UI returned HTTP 200, and the jobs API still reported the original editable rectangle.

## Closed source build and two browser publications

A separate Linux/amd64 Docker-in-Docker engine, CLI host and Chromium browser shared an isolated test perimeter. The nested host had no public route. A connection to public IP 1.1.1.1:80 failed. A registry served the build bases and runtime images at `172.29.239.11:5000`. The approved HTTPS dependency mirror at `mirror.test:8443` (`172.29.239.10`) used a private CA. It served Debian and security, PyPI, the Cargo sparse index and crate payloads, Go modules, npm/Corepack/Yarn, and GitHub source archives. These were controlled test mirrors. The mirror infrastructure could fetch dependencies upstream. This run exercised the private CA. It did not test each package manager against a credential-enforcing mirror.

The first empty-cache snapshot at 20:13:03 UTC showed zero images, containers, volumes and build cache. The source snapshot was `7fa933635014eeb42a18c1e08d522055e8baa7f2`. The server dependency build and export succeeded. During image verification, runc rejected the nested daemon's threaded cgroup. The operator restarted the nested daemon with its stock Docker-in-Docker wrapper and retained its build cache. At 20:28:46 UTC the build resumed at `49768dee7`, which includes the narrower Cargo secret scope and network-disabled webpack step. Both images and their checks completed at 20:37:28 UTC, 24 minutes 25 seconds after the initial start, including the repair. The original CPU limits remained enabled. This evidence covers a cold start with a cached resume across two revisions.

| Built image | Exported digest |
| --- | --- |
| Fork server, platform manifest | `sha256:93ca27d1c46fdf908c794224356e11c2c52f39912f8ce63abd70a239fa9b3435` |
| Fork UI, image index | `sha256:22c7d8d983c5c36e0021fb838ab606d94e757292f89109bf9d0a98999d9d7d34` |

The packet observer counted outbound IPv4 destinations on the nested host's outer interface. It observed the HTTPS package mirror on TCP 8443, the image registry on TCP 5000 and internal DNS at `172.29.239.53` on UDP 53. The trace covers that interface. It does not measure traffic on the mirror's upstream interface or other workloads on the enclosing workstation. A separate invalid configuration returned both `BASE_IMAGE: unapproved host typo.test` and `PIP_INDEX is empty`. The shared-host strace above independently verifies rejection before a network syscall.

Inside the isolated CLI host, the source run used these entrypoints with Compose 5.8.0. Preflight printed all nine effective runtime references in the private registry.

```sh
export DEMO_ENV_FILE=/rehearsal/site.env
demo/stand.sh build
demo/stand.sh preflight
demo/stand.sh up
demo/fill.sh
# In Chromium, resize and save, complete acceptance and publish the individual YOLO files.
demo/verify.sh
```

A second project exercised the prebuilt path using `/rehearsal/ready-images.env`, nine independent runtime references in the private registry, and no build-only settings. It used the same preflight, up, fill, browser and verify sequence. The fork images for this path were staged separately as `:prebuilt`.

| Closed project | Start to usable stand, UTC | Fill | Browser through verifier | Baseline → second publication |
| --- | --- | --- | --- | --- |
| Source images | 20:37:32–20:38:12 (40 s) | 23 s | 16 s | `c0f700c1eb13daa44fa9bce894469f15ffd8c819d1b26b69d46f291cc7af1a48` → `a6a8cc167208f046dc0551e1c721fa07127b1399e45b89df87cb7145cd028f84` |
| Prebuilt images | 20:30:41–20:33:53 (192 s) | 59 s | 18 s | `7588cbd298ed6225dc9ab34318347105edf7cfe156d50652a9762125cd5523c0` → `debfe2e53b4386499f6dd4ecc93889dfd5de845db39d8d86646f876faa16c1ac` |

Both verifiers found exactly one changed object. The boat label, list membership, image bytes and physical addresses passed the same checks as in the local rehearsals. Chromium opened both source-run commits. The original deck embedded the source-run job, export dialog and expanded commit diff. Its final slide used the actual commit IDs and the normalized width from these two lines.

```text
labels/train/yard/truck.txt
- 0 0.508333 0.593333 0.516667 0.386667
+ 0 0.474417 0.582667 0.584500 0.408000
```

## Uninterrupted cold build and browser rehearsal

A second Linux/amd64 Docker-in-Docker daemon started with its cgroups configured and zero images, containers, local volumes and build cache. At revision `d0dc193079156111370df18c0384d2a472ed7fa9`, one `demo/stand.sh build` built and checked both fork images from 20:52:58 to 21:04:56 UTC (718 seconds). The private registry references and image IDs reported by the daemon were:

| Image | Image ID |
| --- | --- |
| `172.29.239.11:5000/cvat/server:demo` | `sha256:6e2aad707b07d205ce3ec53ac5e366d2c5efb6a1fc7239403fbaeb56d83e79de` |
| `172.29.239.11:5000/cvat/ui:demo` | `sha256:9421f609365e10f238a63687a3e20d5155a88f96301dd76f604d49a4ecc1c478` |

Public egress was denied in the isolated rehearsal perimeter. A direct connection to 1.1.1.1:80 failed. The outer-interface observer recorded IPv4 packets only to the package mirror at `172.29.239.10:8443` (TCP), the registry at `172.29.239.11:5000` (TCP) and DNS at `172.29.239.53:53` (UDP).

The stand was up at 21:06:24 UTC and fill completed at 21:06:45. Chromium submitted the edited task through the export dialog in this revision. By 21:06:58, `demo/verify.sh` had matched both commits and found one changed path. Both JPEGs retained their original bytes and physical S3 addresses.

```text
0988f4bdc698fdbcb9ceaaefc37b882418cfcebfa7f9421a09d743969a2d2ebd
712b924005defab73265692e997e36271908daab02d977057c9037c3a2c636b0
labels/train/yard/truck.txt
- 0 0.508333 0.593333 0.516667 0.386667
+ 0 0.474417 0.582667 0.584500 0.408000
```
