# Compare or merge annotations at job boundaries

Reviewers can discuss a frame through issues and comments, compare annotations against validation data, or merge independently annotated consensus replicas. Quality reports preserve comparison results and conflicts under the task or project's quality settings and requirements. Consensus merging has its own operation because it writes annotations into a parent job, a different consequence from inspecting a report.

Implementation references include [review tools](../../cvat-ui/src/components/annotation-page/review), [quality reports](../../cvat/apps/quality_control/queue_manager.py), [quality settings UI](../../cvat-ui/src/components/quality-control), [consensus merge](../../cvat/apps/consensus/merging_manager.py).

Verification references include [quality checks](../../tests/python/rest_api/test_quality_control.py), [requirement hierarchy](../../tests/python/rest_api/test_quality_requirements.py), [consensus workflow](../../tests/python/rest_api/test_consensus.py).
