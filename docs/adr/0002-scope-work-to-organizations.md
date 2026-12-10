# Scope collaborative work to organizations

Invitations, assignments and review comments depend on who is acting and which organization is selected. CVAT authenticates the user, resolves the organization context and applies resource-specific policy to object operations and list queries. Project and task ownership, organization membership and the sandbox therefore remain distinct inputs when the same person uses the UI, a token or an SDK client.

Implementation references include [IAM middleware](../../cvat/apps/iam/middleware.py), [organization roles and invitations](../../cvat/apps/organizations/views.py), [token authentication](../../cvat/apps/access_tokens/authentication.py), [issue and comment routes](../../cvat/apps/engine/urls.py).

Verification references include [membership cases](../../tests/python/rest_api/test_memberships.py), [invitation cases](../../tests/python/rest_api/test_invitations.py), [token cases](../../tests/python/rest_api/test_access_tokens.py), [review client](../../tests/python/sdk/test_issues_comments.py).
