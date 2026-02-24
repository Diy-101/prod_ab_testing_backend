# A/B Platform

- [Runbook запуска и проверки](./Runbook.md)
- [Подробный гайд по Notification Platform](./Notifications.md)
- [Пакет тестовых данных и сценариев демо](./demo/README.md)
  - [Сценарии](./demo/SCENARIOS.md)
  - [Postman коллекция](./demo/postman/ab-platform-demo.postman_collection.json)
- [Архитектурный пакет диаграмм](#c4-диаграммы)
  - [C4 Context](#c4-context)
  - [C4 Container](#c4-container)
  - [C4 Component](#c4-component)
- [Отчёт по тестированию](#отчёт-по-тестированию)
  - [Команды запуска](#команды-запуска)
  - [Unit](#unit-tests)
  - [Integration](#integration-tests)
  - [Список ограничений](#список-ограничений)
- [Набор подтверждений наблюдаемости и эксплуатационной готовности](#набор-подтверждений-наблюдаемости-и-эксплуатационной-готовности)
  - [Пример логов](#пример-логов)
  - [Health/readiness проверки](#healthreadiness-проверки)
  - [Пример метрик](#метрики)
  - [Линтинг и форматирование](#команды-lintformat)
- [Матрица соответствия](#матрица-соответствия)
- [Ключевые архитектурные решения](#ключевые-архитектурные-решения)
- [Карта репозитория](#карта-репозитория)
- [Notification Platform (MVP)](#notification-platform-mvp)
- [Использование ИИ](#использование-ии)
- [Ограничения](#ограничения)


## Использование ИИ
- Частично с использованием ИИ подготовлены материалы в `docs/`.
- Частично с использованием ИИ подготовлены тесты в `tests/`.
- Частично с использованием ИИ реализованы сервисы `event` и `decision` (`app/services/event_service.py`, `app/services/decision_service.py`).
- Часть комментариев и `docstring` в кодовой базе также была подготовлена с помощью ИИ.
- Финальная ответственность за корректность решений и кода остается за владельцем репозитория.


## C4 диаграммы
### C4 Context

Диаграмма контекста показывает границы платформы и внешние роли, которые с ней взаимодействуют: клиент продукта, администратор и аналитик. На этом уровне видно, что все ключевые действия проходят через API, а данные и вычисления распределены между PostgreSQL (транзакционное состояние), Redis (оперативные ключи и брокер задач) и ClickHouse (событийная аналитика), что формирует основу критичного пути принятия решений и отчетности.

```mermaid
flowchart LR
    classDef actor fill:#f6f7fb,stroke:#3b3f55,color:#1f2430;
    classDef system fill:#e8f2ff,stroke:#2f6db3,color:#10233d;
    classDef store fill:#fff6e8,stroke:#c07a1a,color:#3d2a10;

    Product["Клиент продукта / SDK"]:::actor
    Admin["Администратор платформы"]:::actor
    Analyst["Аналитик / Наблюдатель"]:::actor

    subgraph AB["Платформа A/B тестирования Lotty"]
      API["API платформы (FastAPI, /api/v1)"]:::system
    end

    PG[("PostgreSQL: эксперименты, флаги, решения, защитные ограничения")]:::store
    Redis[("Redis: дедупликация и контроль exposure, брокер и backend Celery")]:::store
    CH[("ClickHouse: события и аналитика")]:::store

    Product -->|"POST /decide"| API
    Product -->|"POST /events/batch"| API
    Analyst -->|"GET /reports/experiments/{id}"| API
    Admin -->|"настройка флагов, экспериментов и защитных ограничений"| API

    API -->|"транзакционные операции"| PG
    API -->|"ключи дедупликации и exposure"| Redis
    API -->|"запись событий и чтение агрегатов"| CH
```

### C4 Container

Диаграмма контейнеров раскрывает внутреннюю структуру решения на уровне исполняемых частей: API-контейнер, воркер и контур Celery. Она разделяет синхронный runtime-путь пользовательских запросов, управленческий контур фоновых проверок и отдельный путь очереди задач, за счет чего становится понятно, как система одновременно обрабатывает онлайн-запросы и выполняет регулярные guardrail-проверки без блокировки основного трафика.

```mermaid
flowchart LR
    classDef actor fill:#f6f7fb,stroke:#3b3f55,color:#1f2430;
    classDef app fill:#e8f2ff,stroke:#2f6db3,color:#10233d;
    classDef worker fill:#eef8ee,stroke:#3a8a3a,color:#143114;
    classDef queue fill:#eaf7f6,stroke:#2f8a83,color:#103734;
    classDef data fill:#fff6e8,stroke:#c07a1a,color:#3d2a10;

    Client["Клиент продукта / SDK"]:::actor
    Ops["Оператор / Жюри"]:::actor

    subgraph Runtime["Часть 1: Путь выполнения"]
      API["Контейнер API"]:::app
      PG["PostgreSQL"]:::data
      Redis["Redis"]:::data
      CH["ClickHouse"]:::data

      Client -->|"/api/v1/decide"| API
      Client -->|"/api/v1/events/batch"| API
      Client -->|"/api/v1/reports/*"| API

      API -->|"доменные данные"| PG
      API -->|"ключи дедупликации и exposure"| Redis
      API -->|"события и агрегаты"| CH
    end

    subgraph Control["Часть 2: Путь управления"]
      Worker["Контейнер воркера"]:::worker
      PG2["PostgreSQL"]:::data
      CH2["ClickHouse"]:::data

      Ops -->|"docker compose up -d"| Worker
      Worker -->|"активные эксперименты и защитные ограничения"| PG2
      Worker -->|"метрики окна защитных ограничений"| CH2
      Worker -->|"пауза, откат и уведомления"| PG2
    end

    subgraph CeleryPath["Часть 3: Путь очереди задач Celery"]
      Celery["Планировщик Celery"]:::queue
      Redis2["Redis"]:::data
      Worker2["Контейнер воркера"]:::worker

      Ops -->|"docker compose up -d"| Celery
      Celery -->|"планирование периодических задач"| Worker2
      Celery -->|"брокер и хранилище результатов задач"| Redis2
      Worker2 -->|"чтение задач"| Redis2
      Worker2 -->|"результаты задач"| Redis2
    end

    Ops -->|"docker compose up -d"| API
```

### C4 Component

Диаграмма компонентов фокусируется на критичном бизнес-потоке `decide -> event -> report/guardrail` внутри API-контейнера. Она показывает, какие сервисы участвуют на каждом шаге и в какие хранилища они обращаются: решения и состояние экспериментов в PostgreSQL, событийный контур в ClickHouse и оперативная обработка событий через Redis, что делает путь данных простым для трассировки и проверки.

```mermaid
flowchart LR
    classDef db fill:#fff4e6,stroke:#c97a00,color:#3b2a00;

    Client["Клиент продукта SDK / HTTP"]

    Decide["Decide: FastAPI /api/v1/decide, DecisionService, TargetingService"]
    Event["Event: FastAPI /api/v1/events/batch, EventService"]
    Report["Report: FastAPI /api/v1/reports/experiments/id, ReportService"]
    Guardrail["Guardrail: GuardrailService, проверка порогов и действия"]

    PG[("PostgreSQL: эксперименты, флаги, решения, guardrails")]
    Redis[("Redis: дедупликация событий, exposure gating")]
    CH[("ClickHouse: события и агрегаты отчетов")]

    class PG,Redis,CH db;

    Client --> Decide
    Decide --> PG

    Client --> Event
    Event --> PG
    Event --> Redis
    Event --> CH

    Client --> Report
    Report --> PG
    Report --> CH

    Report --> Guardrail
    Guardrail --> PG
```

```mermaid
flowchart LR
    classDef db fill:#fff4e6,stroke:#c97a00,color:#3b2a00;

    Celery["Celery Worker/Beat: периодические проверки guardrail"]
    Guardrail["GuardrailService: проверка порогов и действия"]
    PG[("PostgreSQL: guardrails и состояния экспериментов")]
    CH[("ClickHouse: метрики для проверок")]

    class PG,CH db;

    Celery --> Guardrail
    Guardrail --> PG
    Guardrail --> CH
```

## Отчёт по тестированию
### Команды запуска:
  ```bash
  python3 -m venv .venv
  make install
  PATH=.venv/bin:$PATH make test
  ```
### Точечный запуск:
  ```bash
  PATH=.venv/bin:$PATH pytest tests/unit -v
  PATH=.venv/bin:$PATH pytest tests/integration -v
  ```
### Unit tests:
  - [Тест сервиса принятия решений](../tests/unit/test_decision_service.py)
  - [Тест сервиса событий](../tests/unit/test_event_service.py)
  - [Тест сервиса отчетов и метрик](../tests/unit/test_report_and_metric_services.py)
  - [Тест сервиса таргетинга](../tests/unit/test_targeting_service.py)
  - [Тест сервиса экспериментов](../tests/unit/test_experiment_service.py)
  - [Тест сервиса флагов](../tests/unit/test_flags_service.py)
  - [Тест сервиса одобрений](../tests/unit/test_approval_service.py)
  - [Тест посева метрик](../tests/unit/test_metric_seeding.py)
  - [Тест здоровья](../tests/unit/test_health.py)
### Integration tests:
  - [Тест API флагов](../tests/integration/test_flags_api.py)
  - [Тест API экспериментов](../tests/integration/test_experiments_api.py)
  - [Тест API одобрений](../tests/integration/test_approvals_api.py)
  - [Тест API групп одобрений](../tests/integration/test_approval_groups_api.py)
  - [Тест API защитных ограничений](../tests/integration/test_guardrails_api.py)
  - [Тест API отчетов](../tests/integration/test_reports_api.py)
  - [Тест API метрик](../tests/integration/test_metrics_api.py)
  - [Тест API пользователей](../tests/integration/test_users_api.py)
### Покрытие тестами:
  - Кодовое покрытие (pytest + coverage):
    - Источник: `coverage.xml` и `htmlcov/index.html`
    - Line coverage: `46.7%` (`1371 / 2936`, `line-rate=0.467`)
    - Branch coverage: `0.47%` (`3 / 642`, `branch-rate=0.004673`)
  - Сценарное покрытие API (Postman/Newman):
    - Источник: `ab-platform-demo.postman_collection.json`
    - Отчеты прогона: `seed-report.json`, `demo-report.json`, `seed-report.xml`, `demo-report.xml`
### Список ограничений:
  - Низкое покрытие ветвлений, требуется расширение веточных тестов для критичных бизнес-веток.
  - Интеграционные тесты зависят от поднятых сервисов Docker (`test-db`, `redis`, `clickhouse`).
  - В текущем наборе нет нагрузочного тестирования и проверок отказоустойчивости под высокой конкуренцией.

## Набор подтверждений наблюдаемости и эксплуатационной готовности
### Пример логов
Логирование происходит в формате JSON и содержит следующие поля:
- timestamp: datetime
- level: string
- service: string
- event: string

[Большой пример логов](./logging_example)
### Health/readiness проверки
Проверка lifeness и readiness: `make health`

Ожидаемо:
'''

API Health:
{
    "status": "healthy"
}

API Ready:
{
    "status": "ready"
}
'''

или


503 {"status":"not_ready","details":"..."}

### Метрики
Бизнес-метрики доступны через API метрик: `GET /api/v1/metrics` (роль ADMIN)
При запуске создаются 7 базовых метрик:
- exposures
- conversions
- conversion_rate
- errors
- error_rate
- avg_latency_ms
- p95_latency_ms

Runtime-метрики сервиса доступны через endpoint: `GET /api/v1/metrics/runtime` (роль VIEWER).
Этот endpoint покрывает критерий B9-3, так как отдает минимум:
- счётчик запросов: `requests_total`
- счётчик ошибок: `errors_total`
- продуктовые счётчики: `decisions_total`, `events_batches_total`, `events_accepted_total`, `reports_generated_total`, `report_finalizations_total`

Пример ответа:
```json
{
  "requests_total": 128,
  "errors_total": 3,
  "decisions_total": 42,
  "events_batches_total": 18,
  "events_accepted_total": 330,
  "reports_generated_total": 7,
  "report_finalizations_total": 2
}
```

### Команды lint/format:
`make lint` - проверка стиля кода

`make format` - форматирование кода

## Матрица соответствия
| ID задания | ID критерия | Проблема/риск | Где реализовано | Как проверяется | Какие данные нужны | Статус |
|---|---|---|---|---|---|---|
| D.4 | B1-1 | Неполные предусловия запуска делают демо невоспроизводимым. | docs/Runbook.md | Проверка наличия разделов с зависимостями, env и сервисами перед запуском. | Чистое окружение, Docker, Python 3.11+, .env из Runbook. | [x] |
| D.4 | B1-2 | Без точных команд жюри не сможет поднять систему одинаково. | docs/Runbook.md, makefile | Выполнить команды из Runbook (`make install`, `docker compose up`, `make health`). | Репозиторий, .venv, docker compose. | [x] |
| D.4 | B1-3 | Скрытые ручные шаги приводят к расхождению результатов запуска. | docs/Runbook.md, makefile | Прогон запуска по шагам из Runbook без ручных правок кода/данных. | Чистая БД, Redis, ClickHouse, Postman/newman (для демо). | [x] |
| D.4 | B1-4 | Если сервис не выходит в ready, критичные сценарии недоступны. | app/main.py, makefile (`health`) | `GET /health`=200 и `GET /ready`=200 после старта зависимостей. | Поднятые PostgreSQL/Redis/ClickHouse. | [x] |
| D.5 | B1-5 | Без сквозного happy-path невозможно подтвердить бизнес-ценность платформы. | docs/demo/SCENARIOS.md, docs/demo/postman/ab-platform-demo.postman_collection.json | Прогон flow `decide -> event -> report/guardrail` (папки 10/20 в Postman). | Seed-данные из `00 - Bootstrap & Setup`. | [x] |
| 3.4 | B2-1 | При отсутствии активного эксперимента выдается не `default`, ломая baseline. | app/services/decision_service.py | `POST /api/v1/decide` для флага без active-эксперимента. | Флаг с `default_value`, субъект `u-001`. | [x] |
| 3.4 | B2-2 | Пользователь вне таргетинга может ошибочно попасть в эксперимент. | app/services/decision_service.py, app/services/targeting_service.py | `POST /api/v1/decide` с контекстом, не проходящим DSL-правило. | Эксперимент с `targeting_rules`, субъект вне сегмента. | [x] |
| 3.4 | B2-3 | Для применимого эксперимента может ошибочно вернуться `default`. | app/services/decision_service.py | `POST /api/v1/decide` для субъекта, проходящего таргетинг и трафик. | Active-эксперимент, варианты, salt, subject в трафике. | [x] |
| 3.5.1 | B2-4 | Недетерминизм ломает интерпретацию результатов эксперимента. | app/services/decision_service.py (`_in_traffic`, `_pick_variant`, `_save_decision`) | Повторный `POST /decide` для того же subject/конфигурации; решение стабильно. | Один и тот же `subject_id`, неизменный salt и веса вариантов. | [x] |
| 3.4 | B2-5 | Игнорирование весов искажает распределение между вариантами. | app/services/decision_service.py (`_pick_variant`), app/services/experiment_service.py (валидация сумм весов) | Серия `POST /decide` по множеству субъектов; сравнение фактической доли с весами. | Набор subject_id (>=1000), эксперимент с заданными weight. | [x] |
| 2.4 | B3-1 | Отсутствие перехода `draft -> in_review` блокирует процесс ревью. | app/services/experiment_service.py (`submit_for_review`), app/services/approval_service.py | `POST /api/v1/experiments/{id}/submit`, проверка статуса `PENDING_APPROVAL`. | Эксперимент в `DRAFT`, экспериментатор и аппруверы. | [x] |
| 2.4 | B3-2 | Даже при выполнении условий статус может не перейти в `approved`. | app/services/approval_service.py (`approve_experiment`) | Аппрувер подтверждает запрос, статус версии становится `APPROVED`. | Запросы на approval, порог одобрений. | [x] |
| 2.4 | B3-3 | Эксперимент может быть запущен без нужного порога одобрений. | app/services/experiment_service.py (`launch_experiment`), app/services/approval_service.py | Попытка запуска до порога должна вернуть ошибку; после порога — `204`. | Эксперимент в `PENDING_APPROVAL`, разные counts approval. | [x] |
| 2.5 | B3-4 | Недопустимые переходы статусов искажают lifecycle. | app/services/experiment_service.py (`ALLOWED_TRANSITIONS`, `_transition`) | Негативные запросы переходов (`launch` не из `APPROVED`, и т.п.) -> `409`. | Эксперименты в разных статусах. | [x] |
| 0.3 | B3-5 | Неназначенные пользователи могут влиять на ревью. | app/services/approval_service.py, app/repositories/approver_group.py | Проверка `get_eligible_approvers` и approve только из группы/админов. | Approver-group для experimenter, тестовые роли. | [x] |
| 4.5 | B4-1 | Невалидные типы событий принимаются и портят аналитику. | app/schemas/event.py, app/services/event_service.py | Отправка события с некорректным типом полей -> 422/отклонение в batch. | Негативный payload с неверными типами. | [x] |
| 4.5 | B4-2 | События без обязательных полей попадают в расчёт метрик. | app/schemas/event.py, app/services/event_service.py | Событие без `event_id/type/timestamp` или required properties отклоняется. | Event type с `required_properties`, неполный payload. | [x] |
| 4.3 | B4-3 | Дубликаты событий двойным счётом искажают метрики. | app/services/event_service.py (Redis dedup `event:{event_id}`) | Повторная отправка того же `event_id`: растёт `duplicates`, не `accepted`. | Batch с повторяющимся `event_id`. | [x] |
| 4.4 | B4-4 | Экспозиция без связи с decision ломает атрибуцию. | app/services/event_service.py | Exposure с валидным `decision_id` записывается и создаёт `exposure:{decision_id}`. | Решение из `/decide`, exposure event. | [x] |
| 4.4.1 | B4-5 | Конверсии без подтверждённой экспозиции могут быть ошибочно учтены. | app/services/event_service.py (`requires_exposure`, pending queue), app/core/init_db.py (metric attribution) | Conversion без exposure откладывается/не учитывается до валидной пары. | Event type с `requires_exposure=true`, conversion до exposure. | [x] |
| 6.2 | B5-1 | Без связи с метрикой guardrail не имеет предмета контроля. | app/models/guardrail.py, app/services/guardrail_service.py | Создание guardrail с `metric_name`; проверка связанного `metric_id`. | Эксперимент и метрика из каталога. | [x] |
| 6.2 | B5-2 | Отсутствие порога guardrail делает правило неработоспособным. | app/models/guardrail.py, app/schemas/guardrail.py | Создание guardrail без порога невозможно, с порогом сохраняется. | Запрос создания guardrail с `threshold`. | [x] |
| 6.3 | B5-3 | Деградация может не быть обнаружена вовремя. | app/tasks/guardrails.py | Прогон `check_all_guardrails`: при breach создаётся trigger. | Active эксперимент, события в окне, guardrail с порогом. | [x] |
| 6.4 | B5-4 | После срабатывания guardrail действие может не выполниться. | app/tasks/guardrails.py, app/services/report_service.py | Для `PAUSE` статус -> `PAUSED`; для `ROLLBACK` вызывается finalize с rollback. | Guardrail с `action=PAUSE/ROLLBACK`, breach-данные. | [x] |
| 6.5 | B5-5 | Срабатывание guardrail не попадает в аудит и недоказуемо. | app/models/guardrail.py (`GuardrailTrigger`), app/tasks/guardrails.py, app/models/notification.py | Проверка записей `guardrail_triggers` и `notifications` после breach. | Эксперимент, guardrail, метрики с breach. | [x] |
| 3.6 | B5-6 | Один пользователь слишком часто участвует в экспериментах, данные смещаются. | app/services/decision_service.py (`MAX_ACTIVE_EXPERIMENTS_PER_SUBJECT`, cooldown) | Многократные `decide` для subject: после порога возвращается `default`. | Subject с историей решений за окно cooldown. | [x] |
| 5.2 | B6-1 | Без фильтра периода отчёт не отражает нужное окно анализа. | app/api/reports.py, app/services/report_service.py | `GET /reports/experiments/{id}?start_date=&end_date=` меняет результат и context. | События в разных временных интервалах. | [x] |
| 5.3 | B6-2 | Только агрегатный отчёт скрывает различия между вариантами. | app/services/report_service.py (`GROUP BY variant_id`) | Проверка `variant_stats` в отчёте по каждому варианту. | Эксперимент минимум с 2 вариантами и событиями. | [x] |
| 5.4 | B6-3 | Если не выводятся выбранные метрики, решение по эксперименту необоснованно. | app/services/report_service.py (`_calculate_metrics`), app/models/experiment.py | В отчёт попадают target и auxiliary metrics из конфигурации версии. | Эксперимент с target/other metrics. | [x] |
| 2.6 | B6-4 | Исход эксперимента нельзя формально зафиксировать для аудита. | app/api/reports.py (`/finalize`), app/services/report_service.py (`finalize_experiment`) | Finalize с `resolution` из набора `rollout/rollback/no_effect`. | Активный эксперимент, авторизованный experimenter/admin. | [x] |
| 2.6 | B6-5 | Решение без объяснения не воспроизводимо для стейкхолдеров. | app/services/report_service.py (`reason` сохраняется в description) | Finalize с reason; проверка сохранённого комментария в эксперименте. | Payload finalize с непустым `reason`. | [x] |
| D.4 | B7-1 | Непрозрачный нейминг усложняет понимание домена. | app/api/*, app/services/*, app/models/* | Ревью имен эндпоинтов/сущностей (`feature_flags`, `experiments`, `guardrails`). | Кодовая база и OpenAPI. | [x] |
| D.4 | B7-2 | Смешанные ответственности усложняют развитие и отладку. | Структура `app/api`, `app/services`, `app/repositories`, `app/models` | Прослеживание критичного пути по слоям без циклических зависимостей. | Карта репозитория и код. | [x] |
| D.6 | B7-3 | Без матрицы трассируемости проверки занимают лишнее время и спорны. | docs/README.md (эта таблица) | Проверка, что для каждого B-критерия есть реализация/проверка/данные/статус. | ТЗ, критерии, код и тесты проекта. | [x] |
| D.4 | B7-4 | Неформализованные архитектурные решения приводят к разночтениям на демо. | docs/README.md (C4 + ограничения), docs/Runbook.md | Сопоставление решений в документации с фактической реализацией в коде. | Документация + код. | [x] |
| D.4 | B7-5 | Без C4 Context неочевидны границы системы и внешние акторы. | docs/README.md (`C4 Context`) | Визуальная проверка диаграммы контекста в документации. | Mermaid/markdown рендер. | [x] |
| D.4 | B7-6 | Без C4 Container сложно понять распределение ответственности по контейнерам. | docs/README.md (`C4 Container`) | Визуальная проверка контейнерной схемы и взаимодействий. | Mermaid/markdown рендер. | [x] |
| D.4 | B7-7 | Без C4 Component критичный путь объясняется фрагментарно. | docs/README.md (`C4 Component`) | Проверка покрытия потока `decide -> event -> report/guardrail`. | Mermaid/markdown рендер. | [x] |
| D.4 | B7-8 | Без карты репозитория жюри медленно ориентируется в коде. | docs/README.md (структура артефактов), README.md | Быстрый переход по основным папкам и входным точкам. | Документация + дерево проекта. | [x] |
| D.7 | B7-9 | Неявные ограничения дают ложное ожидание полноты реализации. | docs/README.md (`Список ограничений`) | Проверка, что ограничения перечислены и связаны с тестами/демо. | Документация проекта. | [x] |
| D.5 | B8-1 | Без негативных тестов ошибки проявляются только на демо/проде. | tests/unit/test_approval_service.py, tests/integration/test_experiments_api.py, tests/integration/test_flags_api.py | Запуск unit/integration, кейсы с ожидаемыми 4xx/ошибками бизнес-правил. | Тестовая БД, Redis, ClickHouse, фикстуры pytest. | [x] |
| D.5 | B8-2 | Без интеграционных тестов не подтверждается межмодульный контракт. | tests/integration/*, docs/demo/postman/* | Запуск интеграционных тестов и Postman критичного пути. | Поднятые зависимости, тестовые токены и данные. | [x] |
| D.4 | B8-4 | Без измеримого отчёта по тестам сложно оценить полноту проверки. | docs/README.md (раздел покрытия), makefile (`test`) | Прогон `make test`, проверка coverage и отчётов newman. | pytest/coverage и Postman reports. | [x] |
| 3.7 | B9-1 | Отсутствие readiness даёт ложную готовность сервиса. | app/main.py (`/ready`), tests/unit/test_health.py, makefile (`health`, `demo-wait-ready`) | `/ready` возвращает `200` при доступности БД/CH и `503` иначе. | Запущенные/остановленные зависимости для позитивного и негативного кейса. | [x] |
| 3.7 | B9-2 | Без liveness невозможно быстро определить жив ли процесс. | app/main.py (`/health`), tests/unit/test_health.py | `GET /health` должен стабильно возвращать `200 {"status":"healthy"}`. | Запущенное приложение. | [x] |
| 2.8 | B9-3 | Без метрик нельзя наблюдать качество сервиса и продуктовый эффект. | app/main.py (middleware counters), app/core/runtime_metrics.py, app/api/metrics.py (`GET /metrics/runtime`) | В демо вызвать `GET /api/v1/metrics/runtime`: есть `requests_total`, `errors_total` и минимум одна продуктовая метрика (`decisions_total`/`events_*`/`reports_*`). | Роль VIEWER (или выше), любой прогон API перед проверкой. | [x] |
| 2.8 | B9-4 | Неструктурированные логи усложняют диагностику инцидентов. | app/utils/logging_utils.py, app/services/* (вызовы `log_event`) | Проверка JSON-логов с полями `timestamp/level/service/event`. | Включённый LOG, вызов API/сервисов. | [x] |
| 2.8 | B9-6 | При росте нагрузки система может деградировать без предсказуемого поведения. | app/tasks/guardrails.py, раздел ограничений в docs/README.md | Описательный аудит: выделены async-обработчики, очередь и ограничения. | Документация + запуск demo-набора. | [x] |
| 2.8 | B9-7 | Без оптимизаций чтения/хранения горячие пути будут деградировать. | app/models/* (индексы), app/services/event_service.py (dedup/pending в Redis), ClickHouse-агрегации в report_service | Ревью схемы (index=true), дедуп-ключей и группировок по experiment/variant. | Схемы БД, Redis/CH конфигурация и события. | [x] |
| D.4 | B10-1 | Без автолинтинга стиль и дефекты накапливаются незаметно. | makefile (`lint`), pyproject.toml (ruff) | Запуск `make lint` без ручных шагов. | .venv с зависимостями. | [x] |
| D.4 | B10-2 | Без автоформатирования кодовая база теряет единообразие. | makefile (`format`), pyproject.toml (black) | Запуск `make format` и проверка изменений форматирования. | .venv с зависимостями. | [x] |

Статусы: `[x]` — реализовано.

Дополнительные фичи из части C на текущем этапе не заявлены и не включены в матрицу (`FX-1`, `FX-2`).

## Ключевые архитектурные решения
Раздел фиксирует принятые технические решения, их причины, риски и где они проявляются в коде/демо.

### 1. Разделение на слои `api -> services -> repositories -> models`
- Проблема: без явных границ сложно сопровождать бизнес-логику и проверять критичный поток.
- Решение: HTTP-контракты и RBAC в `app/api`, бизнес-правила в `app/services`, доступ к данным в `app/repositories`, схемы БД в `app/models`.
- Почему выбрано: проще локализовать дефекты и делать трассировку критичного пути.
- Trade-off: больше файлов и «переходов» при чтении кода.
- Риск: дублирование проверок между API и сервисами.
- Где в коде:
  - `app/api/experiments.py`, `app/api/decide.py`, `app/api/events.py`
  - `app/services/experiment_service.py`, `app/services/decision_service.py`, `app/services/event_service.py`
  - `app/repositories/*`, `app/models/*`
- Где видно в демо: сценарии `B2`, `B3`, `B4`, `B5` в `docs/demo/SCENARIOS.md`.

### 2. Runtime-решения `decide` хранятся как отдельная сущность `Decision`
- Проблема: нужна воспроизводимая связь выдачи варианта с последующими событиями.
- Решение: при `POST /decide` создается/переиспользуется `decision_id`, который затем используется в `events`.
- Почему выбрано: корректная атрибуция и контроль edge-case сценариев.
- Trade-off: дополнительные записи в PostgreSQL и зависимость событий от корректного `decision_id`.
- Риск: рост объема таблицы решений при большом трафике.
- Где в коде:
  - `app/services/decision_service.py` (`_save_decision`, `_is_in_cooldown`)
  - `app/models/decide.py`, `app/repositories/decide.py`
  - `app/services/event_service.py` (валидация `decision_id`, exposure gate)
- Где видно в демо: `B4` (`B4-4`, `B4-5`) и critical flow `decide -> event -> report`.

### 3. Гибрид аналитики: PostgreSQL + Redis + ClickHouse
- Проблема: одна БД неудобна одновременно для транзакционного контура и аналитических агрегаций.
- Решение:
  - PostgreSQL: транзакционное состояние (флаги, эксперименты, approvals, guardrails, decisions).
  - Redis: дедупликация событий и временные pending-очереди.
  - ClickHouse: аналитические события и отчеты.
- Почему выбрано: разнести контуры записи/чтения по типу нагрузки.
- Trade-off: сложнее эксплуатация и больше точек отказа.
- Риск: временная рассинхронизация между контуром событий и отчетом.
- Где в коде:
  - `app/services/event_service.py` (Redis + ClickHouse)
  - `app/services/report_service.py` (агрегации из ClickHouse)
  - `app/main.py` (`/ready` проверяет PostgreSQL и ClickHouse)
- Где видно в демо: `B4`, `B6`, health/readiness проверки.

### 4. Guardrail-проверки выносятся в отдельный фоновый контур
- Проблема: safety-проверки не должны блокировать синхронные runtime-запросы.
- Решение: периодические проверки в Celery (`check_all_guardrails`), с действиями `PAUSE/ROLLBACK`.
- Почему выбрано: разгрузка API и управляемый контур safety.
- Trade-off: eventual consistency (срабатывание может быть не мгновенным).
- Риск: гонка между моментом доставки событий и моментом проверки.
- Где в коде:
  - `app/tasks/guardrails.py`
  - `app/core/celery_app.py`
  - `app/services/guardrail_service.py`, `app/api/guardrails.py` (`check-now`, `triggers`)
- Где видно в демо: `B5` папка Postman, шаги `B5-3..B5-5`.

### 5. Явная модель lifecycle эксперимента через `ALLOWED_TRANSITIONS`
- Проблема: без формальной модели статусов легко допустить некорректные переходы.
- Решение: фиксированный граф переходов и единый код ошибки `EXPERIMENT_INVALID_STATUS_TRANSITION`.
- Почему выбрано: предсказуемость жизненного цикла и проверяемость на демо.
- Trade-off: меньше гибкости для ad-hoc сценариев.
- Риск: при расширении статусов нужно синхронно обновлять все обработчики.
- Где в коде:
  - `app/services/experiment_service.py` (`ALLOWED_TRANSITIONS`, `_transition`)
  - `app/services/approval_service.py` (переход в `APPROVED` при пороге)
- Где видно в демо: `B3` сценарии ревью и lifecycle.

## Карта репозитория
Раздел нужен для быстрого ориентирования жюри: куда смотреть входные точки, доменные модули и критичный поток.

### Точки входа
- API-приложение: `app/main.py`
- Маршрутизация API: `app/api/__init__.py`
- Конфигурация и инфраструктура:
  - `app/core/config.py`
  - `app/core/db.py`
  - `app/core/clickhouse.py`
  - `app/core/redis.py`
  - `app/core/celery_app.py`
- Фоновые задачи: `app/tasks/guardrails.py`

### Основные папки и ответственность
- `app/api` — HTTP endpoints, DI, RBAC.
- `app/services` — бизнес-логика и инварианты.
- `app/repositories` — доступ к данным и запросы.
- `app/models` — ORM-модели (PostgreSQL).
- `app/schemas` — Pydantic-схемы запросов/ответов.
- `app/tasks` — периодические фоновые проверки.
- `app/utils` — утилитарные модули (DSL, логирование, notification dispatcher/noise control).
- `docs` — runbook, архитектура, матрица, демо-сценарии.
- `tests/unit`, `tests/integration` — unit и интеграционные проверки.

### Быстрый маршрут по критичному потоку `decide -> event -> report/guardrail`
1. Runtime решение:
   - `app/api/decide.py`
   - `app/services/decision_service.py`
2. Прием событий и атрибуция:
   - `app/api/events.py`
   - `app/services/event_service.py`
3. Отчетность:
   - `app/api/reports.py`
   - `app/services/report_service.py`
4. Safety-контур:
   - `app/api/guardrails.py`
   - `app/services/guardrail_service.py`
   - `app/tasks/guardrails.py`

### Где смотреть демо-верификацию
- Главный сценарный справочник: `docs/demo/SCENARIOS.md`
- Коллекция для воспроизведения: `docs/demo/postman/ab-platform-demo.postman_collection.json`
- Отчеты прогона: `docs/demo/reports/*`

## Notification Platform (MVP)
- Подробная документация сервиса: `docs/Notifications.md`.
- Контур доставки: `notification_events` (outbox) -> Celery task `dispatch_notification_event` -> канальные адаптеры (Slack Incoming Webhook, Telegram Bot API).
- Конфигурация правил: CRUD в `GET/POST/PUT/DELETE /api/v1/notifications/rules` (только ADMIN).
- Конфигурация каналов: CRUD в `GET/POST/PUT/DELETE /api/v1/notifications/channels` (только ADMIN).
- История отправок и подавлений: `GET /api/v1/notifications/history` (VIEWER).
- Шумоподавление:
  - dedup по ключу события/правила/канала: `600s` (по умолчанию),
  - rate limit: `3` сообщения за `900s` (по умолчанию),
  - при превышении лимита формируется summary-сообщение по окну.
- Secrets интеграций:
  - `NOTIFY_SLACK_WEBHOOKS_JSON` — map alias -> webhook URL,
  - `NOTIFY_TELEGRAM_BOT_TOKEN` — Bot token,
  - секреты не хранятся в БД.
  - пример: `NOTIFY_SLACK_WEBHOOKS_JSON={"demo":"https://hooks.slack.com/services/..."}`
- MVP-события: lifecycle эксперимента, `GUARDRAIL_TRIGGERED`, `GUARDRAIL_ACTION_APPLIED`, ошибки `GUARDRAIL_CHECK_ERROR`, `EVENT_INGESTION_ERROR`, `DELIVERY_ERROR`.
- Runtime-метрики сервиса не расширялись в рамках этой задачи.
- Telegram troubleshooting:
  - `destination` для `TELEGRAM` должен быть chat_id пользователя/группы, не ID бота;
  - если Telegram API возвращает `403: bots can't send messages to bots`, указан ID бота;
  - для личного чата пользователь должен предварительно написать боту (`/start`).

## Ограничения
Раздел фиксирует текущие ограничения решения и где они проявляются в коде/демо.

### 1. Eventual consistency в guardrail-контуре
- Что упрощено: срабатывание guardrail происходит в фоне и не гарантирует мгновенный эффект в момент события.
- Где проявляется в коде:
  - `app/tasks/guardrails.py`
  - `app/core/celery_app.py` (периодичность beat)
- Где проявляется в демо:
  - `B5` сценарии используют `check-now` и polling для стабилизации проверки.

### 2. Ограниченный набор эксплуатационных проверок под нагрузкой
- Что упрощено: нет полноценного нагрузочного профилирования и chaos/failure сценариев.
- Где проявляется в коде:
  - отсутствуют отдельные load/soak тесты и механизмы деградационных алертов уровня SLO.
- Где проявляется в демо:
  - проверяется функциональная корректность, но не throughput/latency под интенсивной конкуренцией.

### 3. Ограниченная полнота тестового покрытия
- Что упрощено: низкое branch coverage, часть бизнес-веток проверяется преимущественно demo-сценариями.
- Где проявляется в коде:
  - покрытие указано в отчете (`coverage.xml`, `htmlcov/index.html`).
- Где проявляется в демо:
  - для критичных критериев используются отдельные Postman-папки (`B2`, `B3`, `B4`, `B5`).

### 4. API проверок guardrail для демо (`check-now`, `triggers`)
- Что упрощено: добавлены служебные endpoint’ы для детерминированной верификации safety-критериев.
- Где проявляется в коде:
  - `app/api/guardrails.py`
  - `app/services/guardrail_service.py`
- Где проявляется в демо:
  - `B5-3..B5-5` используют эти endpoints для воспроизводимой проверки.

### 5. Политика участия субъекта реализована как фиксированные константы
- Что упрощено: пороги cooldown/лимита участия заданы константами в сервисе, а не внешней конфигурацией.
- Где проявляется в коде:
  - `app/services/decision_service.py` (`MAX_ACTIVE_EXPERIMENTS_PER_SUBJECT`, `COOLDOWN_DAYS`, `MAX_EXPERIMENTS_BEFORE_COOLDOWN`)
- Где проявляется в демо:
  - `B5-6` сценарий проверяет поведение на фиксированных значениях.

### 6. Сценарии демо завязаны на последовательность setup-шагов
- Что упрощено: корректность некоторых проверок зависит от предварительной инициализации контекста (`00 - Bootstrap & Setup`).
- Где проявляется в коде:
  - зависимости на collection variables и последовательное создание сущностей в Postman.
- Где проявляется в демо:
  - запуск отдельных папок требует seed/setup (см. `docs/demo/README.md`).
