# lakeFS YOLO publication and reannotation prototype

## Workflow

Use two lakeFS repositories. CVAT is the only writer to its working repository. Tasks select committed images through the existing CVAT storage workflow and retain their input commit. CVAT and external annotation tools publish label edits through lakeFS in the dataset repository. A successful publication exposes a complete Ultralytics YOLO Detection dataset as plain files in one commit.

A task is eligible for plain-file YOLO publication when at least one job contributes to its export and every contributing job currently has stage `acceptance` and state `completed`. An empty set of boxes still counts as annotation work. Jobs used solely for comparison have no bearing on eligibility. A later edit or annotation upload remains eligible while those workflow values hold.

The export worker captures job eligibility, frame membership, explicit frame deletions and the corresponding annotations in one consistent snapshot. Reopening before capture excludes the task. Changes after capture belong to a later publication. Retries of the same operation reuse its captured inputs and skipped-task report.

A direct request for an ineligible task reports that it cannot publish. A project request publishes its eligible tasks together and reports the skipped task IDs. Skipping a task preserves its previously published files and publication baseline. An all-skipped project reports that nothing qualified and creates no dataset commit.

Creating or reopening a reannotation task does not fetch labels from the publication repository. Users who want external corrections in CVAT upload them through the existing annotation import workflow.

Keep one physical copy of each original image. Where the originals already live in durable, immutable external object storage, expose them in both repositories by reference. Their retention must cover every task and published version that uses them. Verify sharing by physical address as well as checksum. Independent uploads can have identical checksums.

## Stable image and label paths

Record the source repository and full object key, the selected revision, and the dataset-relative image path when an image first enters the dataset. Reuse that mapping for subsequent annotation tasks, including tasks created from a later commit containing the same unchanged image. For example, a second task on `camera-a/001.jpg` updates the existing `labels/train/camera-a/001.txt`. The image stays at `images/train/camera-a/001.jpg` and appears once in the split. A relative directory or literal suffix in an original filename is part of its identity.

CVAT's project exporter calls `mangle_image_name` while assembling frames from multiple tasks in a subset. The lakeFS publisher needs the original frame-to-source mapping before this transformation. Simply stripping suffixes would confuse real images such as `001_1.jpg` with generated names. Preserve source directories, and reject genuinely different images that would map to the same YOLO label path (for example, sibling `001.jpg` and `001.png`) before publishing. Keep the fork's existing archive workflow available.

## Per-image publication

An explicitly deleted frame in an eligible task requests removal of its mapped image path, label path and split entry together in the next published version. The immutable original and earlier dataset versions remain readable. Apply each deletion once for that task, source image and publication destination. Once task A has published its deletion, a later publication by task B can restore the image, labels and split entry at the established paths. A fresh export of unchanged A preserves B’s restoration. If A restores and deletes the frame again, that new deletion can remove the image again, even when no export occurred between the two actions. A skipped task, a validation placeholder or a failed conversion supplies no removal request.

For an included image, the exporter writes the converted YOLO detection rows to one label file. A clear removes that file and preserves the image and its split entry. The latest successful publication that edits that image wins. Preserve the other writer's previous version in commit history. CVAT owns the class-ID mapping and train/validation split membership. External tools may edit per-image labels. If a destination commit changes the class mapping or moves an image between splits outside CVAT, pause before publishing any files and report the difference for reconciliation.

For each eligible image in the worker snapshot, successful conversion to zero YOLO detection rows requests a clear on every new publication. This includes a reannotation task that started blank and stayed blank while another tool added published boxes. The same rule applies when the frame contains only CVAT annotations that produce no detection rows. CVAT retains those source annotations. For one or more converted rows, compare with the task’s last published CVAT annotation state and replace the label only when changed. Skipped tasks supply no writes. A manual upload changes the CVAT annotations; only a confirmed publication advances the baseline. A retry of a completed clear returns its original result, preserving any boxes committed by another writer afterward.

For a project-wide export containing multiple edits to one source image, order overlapping edits by recorded annotation revision or an explicit publication order. Project enumeration and task ID do not establish edit order. If the prototype lacks enough history to order overlapping unpublished edits, require an explicit task publication for those images and report the ambiguity before writing.

## Approaches

Use the existing Ultralytics YOLO Detection conversion and publish its file layout with stable source paths. COCO groups many images' annotations in a single file, while YOLO gives independent writers a per-image unit of replacement. Replacing the whole export tree on every run would allow an unrelated label edit to be lost. Two repositories keep CVAT working state independent of consumers editing published labels.

## Acceptance scenario

1. Create a task for two committed images using the existing CVAT API. Annotate both. Verify direct plain-file publication is declined while acceptance is incomplete, then complete acceptance and publish a dataset readable by a YOLO consumer.
2. Reannotate the first source image in another task. Give the second image a new label through an external lakeFS commit. Verify the external edit is visible only in the published dataset until a user uploads it into CVAT. Complete acceptance of the reannotation task, publish, and verify both edits, one image entry per source, stable filenames, and shared physical image addresses.
3. Edit the same first label from both tools and publish in a known order. Verify the later publication wins and the earlier commit still returns its prior contents. Repeat a completed request after an external edit and verify the retry preserves that edit.
4. Publish an accepted blank frame over existing external boxes. Cover both a last-box deletion and a task that was blank throughout. Verify the label disappears, the image remains in the split, and the prior commit still has the boxes. Add external boxes again. Replaying the completed request preserves them; a fresh publication of the accepted blank clears them again. Verify an unchanged nonempty frame preserves its external edits.
5. Exercise identical basenames in different source directories, a genuine suffixed original, and distinct images with colliding YOLO label paths. Verify correct pairing or an explicit collision error with the last published dataset intact.
6. Commit an external class-ID reassignment or split change. Verify publication reports the affected entries and leaves the destination commit intact.
7. Publish a project with eight eligible tasks and two unfinished tasks. Verify the result lists both skipped IDs and preserves their previous files and baselines. Repeat with all tasks ineligible and verify the destination head stays put.
8. Exercise zero contributing jobs, an unfinished contributing job, and an unfinished comparison-only replica alongside completed contributors. Edit or upload boxes on an eligible task while its job stages and states stay the same; verify the updated boxes publish without a second acceptance action.
9. Reopen a contributing job after queueing but before capture and verify its task is excluded. In a separate run, reopen and edit after capture, interrupt the worker, and retry. Verify the captured labels and original eligibility report are used.
10. Publish an image with boxes, mark its frame deleted in an eligible task, and publish again. Verify the image path, label path and split entry disappear together while both the original and the previous published version remain readable. A placeholder or a skipped task makes no removal request.
11. Publish an included frame containing only a tag over existing boxes. Verify the label disappears, the image remains listed, and CVAT retains the tag. Repeat with a supported box plus a tag and verify the box survives conversion. An actual conversion error must leave the destination head intact.
12. At destination X, publish A’s deletion, then publish B’s restoration. Retry A’s completed request and submit a fresh export of unchanged A. Both preserve B’s image, boxes and split entry. Publish A to a second destination that still contains the image and verify its removal there. Restore and delete the frame again in A between exports, then verify that A’s new deletion removes it at X.

## References

- [CVAT project export frame naming](../../../cvat/apps/dataset_manager/bindings.py)
- [CVAT YOLO exporters](../../../cvat/apps/dataset_manager/formats/yolo.py)
- [Ultralytics detection dataset format](https://docs.ultralytics.com/datasets/detect/)
- [lakeFS zero-copy import](https://docs.lakefs.io/guides/import/)
