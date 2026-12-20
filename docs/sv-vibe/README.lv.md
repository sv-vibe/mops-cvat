# mops-cvat

[English](./README.md) · [Русский](./README.ru.md) · **Latviešu**

Serveri un lietotāja saskarni veidojiet no vienas koda versijas. Instalējiet Git un Docker ar BuildKit un palaidiet komandas repozitorija saknes mapē.

```bash
tag="v2.74.1-$(git rev-parse --short=8 HEAD)"
IMAGE="mops-cvat/server:$tag" ./build-server.sh
IMAGE="mops-cvat/ui:$tag" ./build-ui.sh
```

Lai izmantotu Kubernetes, augšupielādējiet abus attēlus klasterim pieejamā reģistrā. Norādiet tos Helm konfigurācijā [helm-chart](../../helm-chart/). [Izvietošana un atcelšana (krieviski)](../deployment.md)

## Labojuma publicēšana lakeFS

Izmantojiet vietējo Linux/amd64 datoru ar Docker Compose v2 un Python 3.9 vai jaunāku versiju. Atbrīvojiet portus 18741 un 18742. Šīs komandas palaiž atsevišķu demonstrācijas vidi.

```bash
cd demo
./stand.sh build
./stand.sh preflight
./stand.sh up
./fill.sh
```

1. Atveriet saiti Acceptance, ko izvada `fill.sh`. Piesakieties kā `presenter` (vietējie piekļuves dati — `./stand.sh credentials`).
2. **Harbor reannotation → Job → Stage → acceptance → State → completed**. Demonstrācijas vide automātiski publicē saglabāto labojumu.
3. Sagaidiet statusu **Requests → Finished**. Salīdziniet abas versijas sadaļā **lakeFS → training → Commits**.
4. `./verify.sh` izvada abu versiju identifikatorus un kravas automašīnas koordinātas pirms un pēc labojuma.

[Demonstrācijas vides instrukcijas (krieviski)](../../demo/README.md)
