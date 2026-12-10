# mops-cvat

Исходный код CVAT Community v2.74.1 с упаковкой для Kubernetes по образцу true-cvat. К возможностям upstream добавлены подключение lakeFS и публикация датасетов Ultralytics YOLO Detection после приёмки. При включённой аналитике доступна штатная ссылка CVAT на Grafana.

Для сборки нужны Git и Docker с BuildKit. Из корня репозитория выполните:

```bash
tag="v2.74.1-$(git rev-parse --short=8 HEAD)"
IMAGE="mops-cvat/server:$tag" ./build-server.sh
IMAGE="mops-cvat/ui:$tag" ./build-ui.sh
```

Для переноса образов в закрытый контур добавьте `SAVE=1` к каждой команде. Основной Helm-чарт находится в `helm-chart/`. Для автоматической разметки можно установить Nuclio отдельным релизом из `helm-chart-nuclio/`.

Порядок установки, параметры зеркал, требования к хранилищу, обновление и откат описаны в [руководстве по развёртыванию](docs/deployment.md). Исходная версия CVAT доступна в ветке `main` и по тегу [v2.74.1](https://github.com/cvat-ai/cvat/tree/v2.74.1). Изменения упаковки ведутся в `develop`, готовое к поставке дерево — в `release`.

[Архитектурные решения по функциям](docs/adr/README.md) и [план проверки](docs/plans/current.md) описывают текущее состояние. [Демонстрационный стенд](demo/README.md) показывает повторную разметку и публикацию.

[Описание CVAT, лицензия и ссылки для пользователей](README.upstream.md) сохранены из исходного релиза.
