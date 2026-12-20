# mops-cvat

[English](./README.md) · **Русский** · [Latviešu](./README.lv.md)

Соберите сервер и интерфейс из одной версии кода. Установите Git и Docker с BuildKit и выполните команды из корня репозитория.

```bash
tag="v2.74.1-$(git rev-parse --short=8 HEAD)"
IMAGE="mops-cvat/server:$tag" ./build-server.sh
IMAGE="mops-cvat/ui:$tag" ./build-ui.sh
```

Для Kubernetes загрузите оба образа в доступный кластеру реестр. Укажите их в параметрах Helm для [helm-chart](../../helm-chart/). [Развёртывание и откат](../deployment.md)

## Публикация исправления в lakeFS

Используйте локальный компьютер с Linux/amd64, Docker Compose v2 и Python 3.9+. Освободите порты 18741 и 18742. Команды запускают отдельный демонстрационный стенд.

```bash
cd demo
./stand.sh build
./stand.sh preflight
./stand.sh up
./fill.sh
```

1. Откройте ссылку Acceptance из вывода `fill.sh`. Войдите как `presenter` (локальные данные для входа — `./stand.sh credentials`).
2. **Harbor reannotation → Job → Stage → acceptance → State → completed**. Стенд автоматически публикует сохранённое исправление.
3. Дождитесь статуса **Requests → Finished**. Сравните оба коммита в **lakeFS → training → Commits**.
4. `./verify.sh` выведет оба ID коммитов и две версии координат грузовика.

[Инструкции для демонстрационного стенда](../../demo/README.md)
