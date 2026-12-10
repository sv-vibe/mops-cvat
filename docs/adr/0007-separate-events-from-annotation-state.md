# Deliver events independently of annotation storage

CVAT records user and server events, supports audit event export and can forward events through Vector to ClickHouse for Grafana dashboards. Applications subscribing to project or organization changes use outbound webhooks with their own delivery history and redelivery. These integrations have separate access checks and delivery paths, so updating an annotation and observing its consequences are different operations.

Implementation references include [event ingestion and export](../../cvat/apps/events/views.py), [analytics deployment](../../components/analytics), [dashboard access](../../cvat/apps/log_viewer), [webhook delivery](../../cvat/apps/webhooks/dispatch.py), [webhook management](../../cvat/apps/webhooks/views.py).

Verification references include [audit events and export](../../tests/python/rest_api/test_analytics.py), [webhook API](../../tests/python/rest_api/test_webhooks.py), [delivery behavior](../../tests/python/rest_api/test_webhooks_sender.py).
