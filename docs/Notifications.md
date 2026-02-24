# Notification Platform (Подробно)

Документ описывает MVP notification-сервис: архитектуру, контракты, правила матчингa, шумоподавление, доставку в каналы и эксплуатацию.

## 1. Назначение

Сервис нужен для оперативных уведомлений о важных изменениях в экспериментах и интеграционных сбоях.

Цели:
- доставлять события не только в UI, но и в рабочие каналы команд;
- отделить генерацию событий от их отправки (асинхронный контур);
- дать администраторам гибкие правила маршрутизации;
- снижать шум через dedup, rate limit и summary-группировку.

## 2. Архитектура

Основной путь:
`domain event -> notification_events (outbox) -> Celery task -> dispatcher -> Slack/Telegram -> notification_dispatches (audit)`

Ключевые компоненты:
- `NotificationService`:
  - CRUD каналов и правил;
  - эмиссия notification-событий;
  - match правил к событиям;
  - рендер сообщения по шаблону.
- `NotificationDispatcher`:
  - применяет шумоподавление;
  - отправляет в каналы;
  - выполняет retry;
  - пишет итоговые статусы доставки.
- `NotificationNoiseControl`:
  - dedup в Redis;
  - rate limit в Redis;
  - summary-счетчики подавленных сообщений.
- Celery tasks:
  - `dispatch_notification_event`;
  - `send_rate_limited_summary`.

Расположение модулей:
- API/бизнес-слой:
  - `app/api/notifications.py`
  - `app/services/notification_service.py`
- Утилиты доставки и шумоподавления:
  - `app/utils/notification_dispatcher.py`
  - `app/utils/notification_noise_control.py`
- Фоновые задачи:
  - `app/tasks/notifications.py`

## 3. Модель данных

### 3.1 `notification_channels`

Назначение: куда отправлять сообщение.

Ключевые поля:
- `name`: уникальное имя канала.
- `channel_type`: `SLACK_WEBHOOK` или `TELEGRAM`.
- `destination`: адрес канала.
- `is_active`: флаг активности.

Семантика `destination`:
- `TELEGRAM`: chat_id (целое число, например `-100...` для группы).
- `SLACK_WEBHOOK`: либо прямой URL webhook, либо alias для резолва из ENV.

### 3.2 `notification_rules`

Назначение: по каким условиям и куда отправлять.

Ключевые поля:
- `source_type`: `EXPERIMENT | FLAG | OWNER | ALL`.
- `source_value`: идентификатор источника для `EXPERIMENT/FLAG/OWNER`.
- `event_types`: список типов событий.
- `severities`: список уровней (`INFO/WARNING/CRITICAL`).
- `metric_names`: фильтр по метрикам.
- `environments`: фильтр по окружениям.
- `active_from_hour_utc`, `active_to_hour_utc`: активное окно по UTC.
- `dedup_window_seconds`: окно дедупликации.
- `rate_limit_count`, `rate_limit_window_seconds`: пороги частоты.
- `grouping_enabled`: включена ли summary-группировка подавленных событий.
- `message_template`: пользовательский шаблон сообщения.

Связь с получателями:
- правило связывается с каналами через `channel_ids`.

### 3.3 `notification_events`

Назначение: outbox событий, которые нужно обработать асинхронно.

Ключевые поля:
- `event_type`, `severity`;
- `experiment_id`, `flag_key`, `owner_id`, `metric_name`;
- `environment`;
- `payload`;
- `occurred_at`.

### 3.4 `notification_dispatches`

Назначение: аудит каждой попытки доставки.

Ключевые поля:
- `event_id`, `rule_id`, `channel_id`;
- `status`;
- `attempt_count`;
- `provider_message_id`;
- `error`;
- `message`;
- `dedup_key`;
- `bucket_start`.

Статусы:
- `PENDING`: создана запись до принятия решения.
- `SENT`: успешно доставлено.
- `FAILED`: ошибка после всех retry.
- `DROPPED_DEDUP`: подавлено дедупликацией.
- `DROPPED_RATE_LIMIT`: подавлено rate limit.
- `SUMMARY_SENT`: отправлено summary по подавлениям.
- `SKIPPED_LOOP`: anti-loop пропуск для `DELIVERY_ERROR`.

## 4. Типы событий (MVP)

Lifecycle:
- `EXPERIMENT_STARTED`
- `EXPERIMENT_PAUSED`
- `EXPERIMENT_RESUMED`
- `EXPERIMENT_FINISHED`

Guardrails:
- `GUARDRAIL_TRIGGERED`
- `GUARDRAIL_ACTION_APPLIED`
- `GUARDRAIL_CHECK_ERROR`

Ошибки интеграций:
- `EVENT_INGESTION_ERROR`
- `DELIVERY_ERROR`

## 5. Как работает match правил

Порядок проверки:
1. `rule.is_active == True`
2. source match (`EXPERIMENT/FLAG/OWNER/ALL`)
3. `event_types` (если список пустой, фильтр не применяется)
4. `severities` (если пустой, фильтр не применяется)
5. `metric_names` (если пустой, фильтр не применяется)
6. `environments` (если пустой, фильтр не применяется)
7. проверка активного окна по UTC

Особенности:
- пустые списки в фильтрах означают catch-all поведение;
- окно времени поддерживает диапазон через полночь.

## 6. Шумоподавление

### 6.1 Dedup

Ключ dedup строится из:
- `rule.id`
- `channel.id`
- `event_type`
- `severity`
- `source` (`experiment_id | flag_key | owner_id`)
- `metric_name`

Если ключ уже существует в Redis в пределах `dedup_window_seconds`, dispatch помечается `DROPPED_DEDUP`.

### 6.2 Rate limit

Алгоритм:
- окно: `rate_limit_window_seconds`;
- счетчик на bucket в Redis;
- если `current <= rate_limit_count`, отправка разрешена;
- если превышен лимит, dispatch получает `DROPPED_RATE_LIMIT`.

### 6.3 Grouping summary

Если `grouping_enabled=True` и событие подавлено rate limit:
- инкрементируется счетчик suppressed;
- планируется единичная summary-задача на конец окна;
- summary приходит отдельным dispatch со статусом `SUMMARY_SENT`.

## 7. Доставка в каналы

### 7.1 Slack

Поддержка `destination`:
- прямой webhook URL;
- alias, который резолвится из `NOTIFY_SLACK_WEBHOOKS_JSON`.

Payload:
- `{ "text": "<message>" }`

### 7.2 Telegram

Используется Bot API `sendMessage`.

Требования:
- задан `NOTIFY_TELEGRAM_BOT_TOKEN`;
- `destination` должен быть валидным `chat_id`;
- `destination` не должен совпадать с ID самого бота.

### 7.3 Retry

Поведение:
- количество попыток: `NOTIFY_DELIVERY_MAX_RETRIES`;
- timeout HTTP: `NOTIFY_HTTP_TIMEOUT_SECONDS`;
- backoff: `1s, 2s, 4s...`.

## 8. Anti-loop

Если отправка провалилась, генерируется `DELIVERY_ERROR`.

Чтобы избежать цикла "ошибка доставки -> попытка доставить ошибку в тот же канал -> снова ошибка":
- при обработке `DELIVERY_ERROR` канал сравнивается с `failed_channel_id`;
- совпадение приводит к `SKIPPED_LOOP`.

## 9. API

Базовый префикс: `/api/v1/notifications`

Каналы (ADMIN):
- `POST /channels`
- `GET /channels`
- `PUT /channels/{channel_id}`
- `DELETE /channels/{channel_id}`

Правила (ADMIN):
- `POST /rules`
- `GET /rules`
- `GET /rules/{rule_id}`
- `PUT /rules/{rule_id}`
- `DELETE /rules/{rule_id}`

История (VIEWER+):
- `GET /history`

Фильтры history:
- `status`
- `event_type`
- `experiment_id`
- `limit`
- `offset`

## 10. Конфигурация ENV

Обязательные/важные переменные:
- `APP_ENV` (например `dev`, `stage`, `prod`)
- `NOTIFY_SLACK_WEBHOOKS_JSON` (JSON object alias -> webhook URL)
- `NOTIFY_TELEGRAM_BOT_TOKEN`
- `NOTIFY_HTTP_TIMEOUT_SECONDS`
- `NOTIFY_DELIVERY_MAX_RETRIES`

Пример:
```env
APP_ENV=dev
NOTIFY_SLACK_WEBHOOKS_JSON={"demo":"https://hooks.slack.com/services/XXX/YYY/ZZZ"}
NOTIFY_TELEGRAM_BOT_TOKEN=123456789:AA...
NOTIFY_HTTP_TIMEOUT_SECONDS=5
NOTIFY_DELIVERY_MAX_RETRIES=3
```

## 11. Быстрая проверка

Через Postman:
- запустить папку `95 - Notifications Demo (Telegram/Slack)`.
- для Telegram выставить `notifyProvider=TELEGRAM`.
- для Slack выставить `notifyProvider=SLACK_WEBHOOK`.

Ожидаемый результат:
- в канале появляется сообщение;
- в `GET /notifications/history` есть запись `status=SENT`.

## 12. Troubleshooting

Симптом: уведомления не приходят, в history `FAILED`.

Проверьте:
- `error` в `/notifications/history`;
- логи `api` и `worker`;
- корректность ENV в контейнере `api` и `worker`;
- что rule и channel активны;
- что событие действительно попадает под фильтры правила.

Частые ошибки:
- `Slack webhook alias '...' not found`:
  - alias не описан в `NOTIFY_SLACK_WEBHOOKS_JSON`.
- `NOTIFY_SLACK_WEBHOOKS_JSON is invalid JSON`:
  - переменная передана не JSON-объектом.
- `Telegram API 403: bots can't send messages to bots`:
  - в `destination` указан ID бота, а не chat_id пользователя/группы.
- `NOTIFY_TELEGRAM_BOT_TOKEN is not configured`:
  - отсутствует токен бота в ENV.

## 13. Ограничения MVP

- Каналы: только `Slack Incoming Webhook` и `Telegram Bot API`.
- Получатели представлены через `channel_ids` (без отдельной сущности user/group).
- Шаблоны сообщений: placeholder-формат (`str.format_map`), без DSL/Jinja.
- Runtime-метрики сервиса уведомлений намеренно не расширялись.
