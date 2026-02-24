# Demo Package

Обязательный демо-артефакт построен на Postman-коллекции.

## Источник сценариев
- Коллекция: `docs/demo/postman/ab-platform-demo.postman_collection.json`
- Полный список сценариев: `docs/demo/SCENARIOS.md`

## Предусловия
- Docker и `docker compose` установлены.
- Установлен `newman` (CLI для запуска Postman-коллекции).

Проверка:
```bash
newman --version
```

Если не установлен:
```bash
npm i -g newman
```

## Автоматическая проверка
Единая команда:

```bash
make demo-verify
```

Цепочка выполнения:
1. `docker-up`
2. `demo-reset`
3. `demo-seed` (folder `00 - Bootstrap & Setup` через newman)
4. full newman run
5. генерация отчета

## Отчеты
Отчеты сохраняются в:
- `docs/demo/reports/seed-report.json`
- `docs/demo/reports/seed-report.xml`
- `docs/demo/reports/demo-report.json`
- `docs/demo/reports/demo-report.xml`
