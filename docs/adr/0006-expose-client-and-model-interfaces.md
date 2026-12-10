# Expose annotation workflows through the API and model interfaces

The web client, CLI and Python SDK reach the same server resources through the REST API. The SDK provides higher-level dataset, PyTorch and local auto-annotation interfaces, while deployed Community models are exposed through the optional Nuclio function service. A local labeling script and a deployed detector or interactor can each produce CVAT annotations, with different installation and execution requirements.

Implementation references include [API contract](../../cvat/schema.yml), [browser client](../../cvat-core/src/api.ts), [SDK layers](../../cvat-sdk/README.md), [CLI commands](../../cvat-cli/src/cvat_cli/_internal), [function requests](../../cvat/apps/lambda_manager/urls.py), [Community model availability](../../site/content/en/docs/annotation/auto-annotation/ai-models.md).

Verification references include [SDK wrappers](../../tests/python/sdk/test_api_wrappers.py), [local auto-annotation](../../tests/python/sdk/test_auto_annotation.py), [PyTorch adapter](../../tests/python/sdk/test_pytorch.py), [CLI cases](../../tests/python/cli), [server functions](../../cvat/apps/lambda_manager/tests/test_lambda.py).
