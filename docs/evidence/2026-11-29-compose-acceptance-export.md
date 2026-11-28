# Automatic re-export on completed acceptance

The rehearsal ran on November 28–29, 2026, Moscow time. The Compose change is in `efbab95ae680420021ad354ea81d012d8b19c222`. The `auto-export` service reused the existing fork server image and called the CVAT API on the demo network. This rehearsal used the shared local Docker engine and fresh project volumes. The [previous source-build and closed-site evidence](2026-11-28-compose-lakefs-demo.md) covers the earlier explicit export workflow.

## Presenter sequence exercised in Chromium

In project `cvat-demo-auto-staged-1128`, `demo/stand.sh up` followed by `demo/fill.sh` published a two-image baseline and prepared job 2. The truck rectangle was already corrected in CVAT. Its original pixel bounds were `[150, 150, 460, 295]` and its saved bounds were `[108, 145, 465, 285]`. The destination still pointed at the baseline.

The operator opened the prepared task. Chromium sent exactly two mutating API calls, both `PATCH /api/jobs/2`. The first set the stage to `acceptance`. After four seconds the branch still pointed at the baseline and CVAT had no publication request for task 2. The second set the state to `completed`. The browser sent zero annotation writes and zero export submissions. The Compose service submitted publication `d572f2ee-c238-49c6-9e39-35109a3cb0cc`, and the CVAT worker finished the request. Chromium opened both lakeFS commits and their file diff. The accepted-job and diff captures are embedded in the revised presentation.

```text
7bf13b79214c9259648ec52867490c52bb9666464ca1c5686a1bde83b529a655
dfedee06abbc18b72af893bb800175a2ba812ccc4ac923f6e877c8163f4e6fc1
labels/train/yard/truck.txt
- 0 0.508333 0.593333 0.516667 0.386667
+ 0 0.477500 0.573333 0.595000 0.373333
```

`demo/verify.sh` matched the service's saved request ID and publication UUID to the completed CVAT request and lakeFS commit. The diff contained only the truck label. The boat label, split lists, class map, both JPEGs and their physical S3 addresses passed verification. A separate browser rehearsal in `cvat-demo-auto-1128` also exercised the opposite partial state. Setting `completed` during the `annotation` stage produced no publication request.

## Rearming and restart

On reopening job 2, the service observed the incomplete state and persisted a new publication UUID. The next saved correction and completed acceptance produced another commit. Restarting the service with the job still accepted preserved the existing requests.

For a subsequent cycle the operator paused the isolated export worker, completed acceptance and waited for the service to submit its request. The operator then restarted the service while the worker was still paused. Both submissions used the same request ID and UUID, `166e0d54-40ec-4fef-a5ed-3fc5d117e5c3`. After the worker resumed, CVAT reported one additional finished request. Its commit was `3a69b256343378f5fd9ba80452bc08c80cbc671d54eb757d4ba240494407cd07`. Repeating fill and verify preserved that commit. The trigger samples the job about every two seconds while waiting. A subsequent cycle requires it to observe the job leave completed acceptance.

## Live handoff

The separate `cvat-demo-presentation` project retained its original baseline, `e09b21df8eeef78d9a6c4e808342ab34e22feaa58b951945e660763737fd4f70`. Job 2 was left in `annotation / new` with the corrected box saved and its export watcher running. The presenter can set the two workflow fields on the [task page](http://localhost:18741/tasks/2). The [Russian instructions](../../demo/README.md) explain how to watch the request and verify the result.
