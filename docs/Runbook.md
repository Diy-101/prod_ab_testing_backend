# Runbook запуска и проверки

## 1. Назначение
Документ описывает воспроизводимый запуск решения и проверку его работоспособности для жюри.

## 2. Предусловия
- ОС с Docker Engine + Docker Compose Plugin (`docker compose version` должен отрабатывать без ошибок).
- Запуск из корня репозитория: `thehorsediy101`.
- Свободен порт `80`.

## 3. Переменные окружения
Для запуска используется только файл `.env`.

### 3.1 Обязательный файл
- `.env` в корне проекта.

### 3.2 Полный набор переменных `.env`

```env
PROJECT_NAME=Lotty A/B Platform
VERSION=0.1.0
API_V1_STR=/api/v1

SECRET_KEY=my_secret_key
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30

DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/lotty

REDIS_URL=redis://redis:6379/0
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=

CLICKHOUSE_URL=http://clickhouse:8123

ADMIN_EMAIL=admin@admin.com
ADMIN_PASSWORD=admin123456

LOG=false
LOG_LEVEL=INFO
LOG_FILE_PATH=logs/app.log
```

Примечание:
- В Docker-запуске `DATABASE_URL` для контейнера `api` переопределяется на `db:5432` через `docker-compose.yml`.
- Для записи структурированных логов в файл включите `LOG=true`.
- Логи пишутся в `logs/app.log` и доступны на хосте (volume `./logs:/app/logs` для `api` и `worker`).

## 4. Точный запуск (команды из makefile)
Из корня репозитория выполнить:

```bash
make docker-up
```

Expected output (фрагменты):
- Сообщение `✓ API запущен`.
- Нет ошибок `ERROR`.

## 5. Команды проверок (команды из makefile)

### 5.1 Проверка `/health` и `/ready`
```bash
make health
```

Expected output:
- Блок `API Health:` с корректным JSON-ответом.
- Блок `API Ready:` с корректным JSON-ответом.
- Оба endpoint доступны без ошибок.

### 5.2 Проверка логов API (при проблемах)
```bash
make docker-logs
```

Expected output:
- Нет аварийных завершений (`Traceback`, повторяющихся `ERROR`, циклических отказов подключения).

## 6. Проверка тестов (рекомендовано)

```bash
python3 -m venv .venv
make install
PATH=.venv/bin:$PATH make test
```

Expected output:
- `pytest` завершается успешно (`passed`).

## 7. Остановка (команды из makefile)

```bash
make docker-down
```

Expected output:
- Сообщение об остановке API без ошибок.

## 8. Критерий "запуск успешен"
Запуск считается успешным, если одновременно выполняются условия:
- `make docker-up` завершился без ошибок и вывел `✓ API запущен`.
- `make health` показывает успешные ответы для `/health` и `/ready`.
