# Helm-чарт Nuclio

Установите [Nuclio](https://nuclio.io) отдельным релизом в том же пространстве
имён, что и CVAT. Чарт содержит шаблоны `nuclio/nuclio` версии `0.22.0`.

```sh
helm upgrade --install nuclio ./helm-chart-nuclio --namespace cvat -f nuclio.values.yaml
```

В values-файле CVAT укажите имя сервиса, который создал релиз Nuclio.

```yaml
nuclio:
  enabled: true
  dashboard:
    host: nuclio-dashboard
```

- Репозитории и теги образов контроллера, панели, автоскейлера, DLX, Kaniko
  и его init-контейнеров задаются через `*.image.repository` и `*.image.tag`.
- Для реестра образов функций задайте нужные адреса в `registry.pushPullUrl`,
  `registry.runRegistryURL`, `registry.loginUrl`, `registry.defaultBaseRegistryURL`,
  `registry.defaultOnbuildRegistryURL` и `registry.dependantImageRegistryURL`.
- Имя существующего секрета реестра задаётся в `registry.secretName`. Чтобы
  чарт создал секрет, передайте `registry.loginUrl` и `registry.credentials`
  с полями `username` и `password` в отдельном values-файле.
- Хост Ingress панели задаётся в `dashboard.ingress.hosts`. По умолчанию
  используется `nuclio.local`.
