
# Helm-чарт CVAT

Зависимости входят в `charts/` и зафиксированы в `Chart.lock`. Для установки
из этого каталога достаточно Helm и доступа к кластеру.

```sh
helm template cvat ./helm-chart --namespace cvat -f values.yaml
helm upgrade --install cvat ./helm-chart --namespace cvat --create-namespace -f values.yaml
```

Для автоматической аннотации установите [чарт Nuclio](../helm-chart-nuclio/README.md)
отдельным релизом и настройте `nuclio.dashboard.host` в values-файле CVAT.

[Руководство CVAT по развёртыванию в Kubernetes](https://docs.cvat.ai/docs/administration/advanced/k8s_deployment_with_helm/)
