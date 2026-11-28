# Compose demo for CVAT publication and reannotation

**Goal.** A presenter can start the stand from a checkout, fill it, and demonstrate a changed YOLO label in lakeFS. For a closed environment, the operator sets package sources and image locations in one local file. Sites can supply their own Artifactory URLs or other internal mirrors.

**Product baseline.** Use merged CVAT revision `da6c73037bd6` on `origin/develop` as the initial product baseline. Record the full source commit used for the rehearsal. The server and UI archives named `5315a2c5` predate the publication feature. Build both images from the selected source. The [publication design](../specs/2026-11-28-lakefs-yolo-prototype-design.md) describes the product behavior.

The later presenter revision stages a saved correction and triggers the second publication when the prepared job reaches completed acceptance. The current steps are in the [demo README](../../../demo/README.md).

## 1. Configure every dependency location in one file

- [x] Ship `demo/demo.env.example` with documented public defaults. The operator copies it to `demo/demo.env` (gitignored) and edits the entries that differ at their site. Use a shared loader for the stand, build, fill and verification commands. Pass the same resolved values to Compose and the existing build scripts, including when invoked from another directory. Keep site hostnames and credentials out of the example.
- [x] In explicit closed-site mode, validate every dependency location needed by the selected operation before the first registry probe, image pull, or package download. Read the explicit list of approved registry and package hostnames from `demo/demo.env`. Compare the effective host of each required image, package or archive source against it, including implicit registry defaults. Report all missing settings and unlisted hosts together by setting name. Exercise the failure path with a missing override and a mistyped mirror hostname and verify zero network requests.
- [x] Expose the existing builder inputs below. Document the expected URL or image-reference syntax with a concrete example per setting. Retain lockfiles and integrity checks when changing locations.

  | Inputs | Settings in the site file |
  | --- | --- |
  | Debian packages and security updates | `APT_REMOTE`, `APT_SECURITY_REMOTE` |
  | Python packages and build dependencies | `PIP_INDEX` |
  | Cargo crates and Go modules | `CARGO_INDEX`, `GO_PROXY` |
  | npm, Yarn and Corepack downloads | `NPM_REGISTRY`, passed to all three clients |
  | OpenH264, FFmpeg, Datumaro and Smokescreen source archives | `GITHUB_PROXY` |
  | Python, Rust, Go, Node and Nginx build-stage images | `BASE_IMAGE`, `RUST_IMAGE`, `GOLANG_IMAGE`, `NODE_IMAGE`, `NGINX_IMAGE` |

- [x] Expose a full image reference for each runtime image in the same file. Cover the fork server (shared by API and workers), fork UI, PostgreSQL, Redis, Kvrocks, OPA, Traefik, lakeFS, MinIO, and any distinct helper image used by fill or verification. Accept independent registry hosts, nested paths, tags and digests. For a local build, map the fork server and UI output tags to the images Compose starts. For prebuilt images, allow digest references directly. Rehearse startup and fill with only runtime image settings and their registry access configured. Only a source build checks build bases, package mirrors and build credentials.
- [x] Add `./stand.sh build` to invoke the existing builders with this configuration. Document how to start with locally built images or pull the configured equivalents. Trace all enabled stages and helpers for additional download sites, including transitive installer downloads. Route any additional required settings through the same file. The site file accepts paths to a company CA and separate package-manager credential files. Pass credentials only to the build steps that need them using secret mounts. Keep tokens out of URLs, image layers and logs. Document how the Docker daemon trusts and authenticates to the site registry for base and service image pulls.
- [x] Verify effective runtime references with `docker compose config --images` using the demo configuration. An isolated cold build and live demo against controlled test mirrors satisfies closed-site acceptance. Block public egress from the rehearsal host and build and runtime containers. Record the mirror hosts used, the cache starting state and the observed network destinations in dated evidence.

## 2. Ship a self-contained Compose stand

- [x] Add `demo/compose.yaml` and `demo/stand.sh`. Include the mounted configuration files alongside Compose so the stand runs from the checkout. Use the upstream Compose service commands and the merged lakeFS/MinIO test configuration as references.
- [x] Run the fork UI, API, required CVAT workers, database, Redis, Kvrocks, OPA and routing alongside lakeFS and MinIO. Use project-scoped volumes and configurable host ports for the two browser UIs. Disable optional analytics and its Grafana plugin download. Generate local demo credentials once and retain them across restarts.
- [x] Configure persistent lakeFS metadata and object data, two separate managed repository namespaces and a dedicated immutable originals prefix. Enable lakeFS Actions and the Lua pre-merge hook. Allow the CVAT server and workers to reach the stand's lakeFS REST and S3 gateway through the existing outbound proxy.
- [x] Implement `./stand.sh preflight`, `up`, `status` and `down`. Preflight reports effective image references and package sources with credentials redacted, checks required images or registry access, and checks host ports and local prerequisites. Startup waits for usable APIs, database migrations and export processing with a timeout and actionable diagnostics. Ordinary shutdown retains volumes.

## 3. Fill the stand and leave the next edit for the presenter

- [x] Add `demo/fill.sh` with its API client running inside a pinned container. Generate or bundle two recognizable images with distinct objects and source-relative paths. Use fixed demo identities and real MinIO, lakeFS and CVAT APIs. Bootstrap the first local CVAT account using the supported management command. Keep credentials out of console output.
- [x] Upload the two originals once, import them by reference into the working repository, and register a commit-pinned source and writable publication target in CVAT. Create a labeled project and a two-image task, add boxes, finish acceptance, and publish the baseline using **Ultralytics YOLO Detection 1.0** with images and individual files enabled. Poll the actual export request and record its commit.
- [x] Prepare a second task for one of the same images. Import its existing annotation through CVAT's supported import workflow so the presenter sees a box to adjust. Scope the import to that task's image. A newly created task does not automatically load published labels. Fill ends at the published baseline. The presenter opens the prepared job, moves the existing box, saves it, completes acceptance and initiates the second publication live.
- [x] Print links to the reannotation job, lakeFS baseline and publication destination. Keep resumable state in the demo volume. On a repeated or interrupted fill, reconcile the recorded IDs and commits, reuse the same publication UUID for a retry, and preserve presenter edits. Provide an explicit reset scoped to the named demo project for a fresh rehearsal.
- [x] Add `demo/verify.sh` to compare the final publication against the recorded baseline. Check that the CVAT request commit matches lakeFS, the edited label changed at its original path, the other label and split membership stayed stable, and both commits still resolve. Check the source and published image's physical S3 address as well as its bytes. Print the two commit IDs and the changed path for the audience.

## 4. Deliver the talk and rehearse the exact handoff

- [x] Ship an editable Russian PowerPoint deck with Russian presenter notes for engineers and annotators, a matching PDF with embedded visuals, and a short Russian `demo/README.md` with setup and presenter commands. Target five slides and a ten-minute slot. Cover the example image, the stand's architecture, what fill prepared, the live edit and acceptance steps, and the before/after lakeFS diff. Include speaker notes with the actual UI labels and the point to switch from slides to CVAT.
- [x] Rehearse on a fresh Linux/amd64 Docker host with empty image caches, access to the configured internal mirrors, and public egress denied. Start from a checkout and a copy of the site file. Follow the README to build both fork images from cold caches, start the stand and fill it. Separately exercise the prebuilt-image startup path. Open the printed job, move and save the box, complete acceptance, publish, open both commits and run the verifier. Capture presentation screenshots from this run.
- [x] Repeat fill, interrupt and resume it, restart the stack with its volumes, and rehearse again after an explicit demo reset. Record the tested source revision, image digests, host requirements, measured startup/fill times, and a sample commit comparison in dated evidence. Open the packaged PPTX and PDF offline and check legibility at presentation size.

**Handoff criterion.** A colleague can run the presentation from the checkout using Docker Engine, Compose and the provided scripts. To move to a closed site, they edit one local file to point all package and image lookups at the site's available mirrors. Record the rebuild and live publication results in dated evidence.
