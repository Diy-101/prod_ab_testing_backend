# SCENARIOS (Postman Source of Truth)

Сценарии из коллекции `docs/demo/postman/ab-platform-demo.postman_collection.json` с ожидаемыми результатами.

## 00 - Bootstrap & Setup
| Flow | Scenario | Expected Result |
|---|---|---|
| 00 | Init Run Context + Health | `200`, health-ответ сервиса |
| 00 | Login Admin | `200`, в ответе есть `access_token` |
| 00 | Register Experimenter | `200`, роль пользователя `EXPERIMENTER` |
| 00 | Register Approver | `200`, роль пользователя `APPROVER` |
| 00 | Login Experimenter | `200`, в ответе есть `access_token` |
| 00 | Login Approver | `200`, в ответе есть `access_token` |
| 00 | List Metrics (Admin) + Pick Defaults | `200`, непустой массив метрик |
| 00 | Ensure Event Type: conversion | `201` или `400` (тип уже существует) |
| 00 | Ensure Event Type: error | `201` или `400` (тип уже существует) |
| 00 | Create Approver Group for Experimenter | `200`, группа создана |

## 10 - Happy Path
| Flow | Scenario | Expected Result |
|---|---|---|
| 10 | Create Feature Flag (Happy) | `201`, создан флаг (`id`, `key`) |
| 10 | Get Feature Flag by ID | `200`, возвращается созданный флаг |
| 10 | Create Experiment Draft (Happy) | `201`, статус версии `DRAFT` |
| 10 | Submit Experiment for Approval | `204` |
| 10 | Get Pending Approvals (Approver) | `200`, в списке есть approval текущего эксперимента |
| 10 | Approve Experiment | `200`, `status = APPROVED` |
| 10 | Check Experiment Status = APPROVED | `200`, `current_version.status = APPROVED` |
| 10 | Launch Experiment | `204` |
| 10 | Check Experiment Status = ACTIVE | `200`, `current_version.status = ACTIVE` |

## 15 - Happy Path E2E (decide -> event -> result)
| Flow | Scenario | Expected Result |
|---|---|---|
| 15 | Create Feature Flag (Happy) | `201`, создан флаг (`id`, `key`) |
| 15 | Get Feature Flag by ID | `200`, возвращается созданный флаг |
| 15 | Create Experiment Draft (Happy) | `201`, статус версии `DRAFT` |
| 15 | Submit Experiment for Approval | `204` |
| 15 | Get Pending Approvals (Approver) | `200`, в списке есть approval текущего эксперимента |
| 15 | Approve Experiment | `200`, `status = APPROVED` |
| 15 | Check Experiment Status = APPROVED | `200`, `current_version.status = APPROVED` |
| 15 | Launch Experiment | `204` |
| 15 | Check Experiment Status = ACTIVE | `200`, `current_version.status = ACTIVE` |
| 15 | Decide (Targeted Subject) | `200`, есть `decision_id` для целевого флага |
| 15 | Event Batch: Exposure | `200`, событие принято |
| 15 | Event Batch: Conversion | `200`, событие принято |
| 15 | Report: Get Experiment Report | `200`, отчет по эксперименту возвращен |

## 20 - Critical Flow (decide -> event -> report/guardrail)
| Flow | Scenario | Expected Result |
|---|---|---|
| 20 | Decide (Targeted Subject) | `200`, есть `decision_id` для целевого флага |
| 20 | Event Batch: Exposure | `200`, событие принято |
| 20 | Event Batch: Conversion | `200`, событие принято |
| 20 | Report: Get Experiment Report | `200`, отчет по эксперименту возвращен |
| 20 | Guardrail: Create on Stop Metric | `201`, guardrail создан |
| 20 | Guardrail: List by Experiment | `200`, guardrail присутствует в списке |
| 20 | Finalize Experiment via Reports | `200`, эксперимент успешно финализирован |

## B2 - Feature Flags и выдача вариантов
| Flow | Scenario | Expected Result |
|---|---|---|
| B2 | B2 Init Context + Health | `200`, контекст запуска и переменные прогона инициализированы |
| B2 | B2 Setup: Create Feature Flag | `201`, создан B2 флаг |
| B2 | B2-1 Positive: default when no active experiment | `200`, для флага без active-эксперимента возвращается `default` |
| B2 | B2 Setup: Create/Submit/Approve/Launch Experiment | `201/204/200/204`, эксперимент переведен в `ACTIVE` |
| B2 | B2-1 Negative: variant appears after activation | `200`, после активации возвращается variant (не default) |
| B2 | B2-2 Positive: default for non-targeted subject | `200`, субъект вне таргетинга получает `default` |
| B2 | B2-2 Negative: targeted subject gets variant | `200`, субъект в таргетинге получает variant |
| B2 | B2-3 Positive: variant when experiment is applicable | `200`, при применимости возвращается variant |
| B2 | B2-3 Negative: default when experiment is not applicable | `200`, при неприменимости возвращается `default` |
| B2 | B2-4 Positive/Negative Guard (deterministic) | `200`, повторный decide для того же subject не меняет результат |
| B2 | B2-5 Positive/Negative: weighted distribution probe | `200`, распределение по выборке учитывает веса, без системного перекоса |

## B3 - Эксперименты: жизненный цикл и ревью
| Flow | Scenario | Expected Result |
|---|---|---|
| B3 | B3 Init Context + Health | `200`, контекст прогона B3 инициализирован |
| B3 | B3 Setup: Create Feature Flag + Create Experiment Draft | `201/201`, созданы флаг и draft-эксперимент |
| B3 | B3-1 Positive: submit draft -> in_review | `204`, submit проходит штатно |
| B3 | B3-1 Verify: status is PENDING_APPROVAL | `200`, статус версии `PENDING_APPROVAL` |
| B3 | B3-3 Negative: launch blocked before enough approvals | `409`, запуск до одобрений блокируется |
| B3 | B3-2 Positive: in_review -> approved when conditions met | `200`, approval применяется |
| B3 | B3-2 Verify: experiment status APPROVED | `200`, статус версии `APPROVED` |
| B3 | B3-3 Positive: launch allowed after required approvals | `204`, запуск после одобрений разрешён |
| B3 | B3-3 Verify: status ACTIVE after launch | `200`, статус версии `ACTIVE` |
| B3 | B3-4 Negative: invalid transition ACTIVE -> in_review is blocked | `409`, недопустимый переход заблокирован |
| B3 | B3-5 Setup: Create/Submit Policy Experiment | `201/201/204`, эксперимент на ревью-группу создан и отправлен |
| B3 | B3-5 Negative: non-assigned approver cannot approve | `404`, неназначенный аппрувер не может влиять на ревью |
| B3 | B3-5 Positive: assigned approver can approve | `200`, назначенный аппрувер успешно одобряет |

## B4 - События и атрибуция
| Flow | Scenario | Expected Result |
|---|---|---|
| B4 | B4 Init/Setup (flag + experiment + launch + decide) | `200/201/204`, подготовлен валидный `decision_id` и активный эксперимент |
| B4 | B4-1: reject event with invalid field types | `422`, событие с неверными типами полей отклоняется |
| B4 | B4-2: reject event with missing required fields | `422`, событие без обязательных полей отклоняется |
| B4 | B4-3 Positive: first event accepted | `200`, первое событие учитывается (`accepted >= 1`) |
| B4 | B4-3 Negative Guard: duplicate does not count as new | `200`, дубликат учитывается как `duplicates`, но не как новое `accepted` |
| B4 | B4-4: exposure keeps valid decision_id link | `200`, exposure с корректным `decision_id` принимается без `rejected` |
| B4 | B4-5 Step 1: conversion arrives without exposure | `200`, конверсия без пары не отклоняется, но ждёт exposure |
| B4 | B4-5 Step 2: report before exposure has no conversion | `200`, до пары `decision/exposure` конверсии в отчёте нет |
| B4 | B4-5 Step 3: send matching exposure | `200`, после exposure отложенная конверсия может быть атрибутирована |
| B4 | B4-5 Step 4: report after exposure includes conversion | `200`, после валидной пары конверсия появляется в отчёте |

## B5 - Устойчивость и safety-механики
| Flow | Scenario | Expected Result |
|---|---|---|
| B5 | B5 Setup: main experiment + decide | `201/204/200`, подготовлен активный эксперимент и `decision_id` |
| B5 | B5-1/B5-2: create guardrail with metric and threshold | `201`, в guardrail сохранены `metric_name` и `threshold` |
| B5 | B5-3 Setup: send exposure + error | `200`, подготовлены данные деградации |
| B5 | B5-3: run guardrail check now | `200`, принудительная проверка guardrail выполнена |
| B5 | B5-4: action applied (experiment paused) | `200`, после срабатывания guardrail статус эксперимента `PAUSED` |
| B5 | B5-5: trigger is recorded in audit | `200`, в истории trigger есть `metric_id/threshold/triggered_at/action` |
| B5 | B5-6 Setup: cooldown experiments (1..4) | `201/204`, подняты эксперименты для проверки лимита участия |
| B5 | B5-6 Steps 1..3 | `200`, субъект участвует в первых трёх экспериментах |
| B5 | B5-6 Final: cooldown forces default | `200`, при повторном участии срабатывает ограничение и возвращается `default` |

## 30 - Negative Path
| Flow | Scenario | Expected Result |
|---|---|---|
| 30 | Unauthorized: List Flags Without Token | `403` |
| 30 | Forbidden: Approver Creates Flag | `403`, `code = PERMISSION_DENIED` |
| 30 | Duplicate Flag Key | `400`, `code = FLAG_KEY_ALREADY_EXISTS` |
| 30 | Create Feature Flag for Negative Experiment Cases | `201` |
| 30 | Experiment Create Fails: Control != Flag Default | `400`, message содержит про контрольный вариант |
| 30 | Experiment Create Fails: Weights != Traffic | `400`, `code = EXPERIMENT_WEIGHTS_INVALID` |
| 30 | Experiment Create Fails: Missing Target Metric | `400`, `code = BAD_REQUEST` |
| 30 | Create Single-Variant Experiment (Draft) | `201` |
| 30 | Submit Single-Variant Experiment Fails | `400`, message содержит `минимум 2 варианта` |
| 30 | Approve Without Pending Approval Fails | `404`, `code = APPROVAL_NOT_FOUND` |
| 30 | Launch Non-Approved Experiment Fails | `409`, `code = EXPERIMENT_INVALID_STATUS_TRANSITION` |
| 30 | Decide with Unknown Flag -> Partial Status 207 | `207`, в `errors` есть неизвестный флаг |
| 30 | Events Batch with Invalid decision_id | `200`, событие отклонено как невалидное |
| 30 | Create Guardrail with Non-Catalog Metric Fails | `400`, `code = BAD_REQUEST` |

## 40 - Edge Cases
| Flow | Scenario | Expected Result |
|---|---|---|
| 40 | Decide Partial Success (Known + Unknown) | `207`, частично успешный ответ |
| 40 | Decide with Empty Flags | `200`, пустой `decisions` без ошибок запроса |
| 40 | Create Event Type with Required Property | `201` |
| 40 | Event Missing Required Property -> Rejected | `200`, `rejected > 0` |
| 40 | Event Dedup - First Insert | `200`, `accepted >= 1` |
| 40 | Event Dedup - Second Insert (Duplicate) | `200`, `duplicates > 0` |
| 40 | Report with Explicit Date Window | `200`, в `context` есть `window_start/window_end` |
| 40 | Update Non-DRAFT Experiment -> Fails | `400`, `code = BAD_REQUEST` |
| 40 | Create Flag for Invalid DSL Case | `201` |
| 40 | Create Experiment with Invalid DSL -> 422 | `422`, `code = VALIDATION_FAILED` |

## 90 - Extended Lifecycle Flow
| Flow | Scenario | Expected Result |
|---|---|---|
| 90 | Create Lifecycle Flag | `201` |
| 90 | Create Lifecycle Experiment Draft | `201`, версия в `DRAFT` |
| 90 | Submit Lifecycle Experiment | `204` |
| 90 | Approve Lifecycle Experiment | `200`, `status = APPROVED` |
| 90 | Launch Lifecycle Experiment | `204` |
| 90 | Pause Active Experiment | `204` |
| 90 | Resume Paused Experiment | `204` |
| 90 | Negative Finish Without Winner | `400`, `code = BAD_REQUEST` |
| 90 | Finish Active Experiment (Winner) | `204` |
| 90 | Archive Finished Experiment | `204` |

## 95 - Notifications Demo (Telegram/Slack)
Prerequisite:
- для Telegram: задать `notifyTelegramGroupChatId` (preferred) или `notifyTelegramChatId`;
- для Slack: задать `notifySlackWebhookAlias` (или `notifySlackWebhookUrl`) и `notifyProvider=SLACK_WEBHOOK`.
Важно для Telegram: это должен быть `chat_id` пользователя/группы, а не ID самого бота. Для личного чата пользователь должен сначала нажать `/start` у бота.

| Flow | Scenario | Expected Result |
|---|---|---|
| 95 | N95 Init Context + Health | `200`, контекст и переменные N95 инициализированы |
| 95 | N95 Login Admin | `200`, получен `adminToken` |
| 95 | N95 Register Experimenter | `200`, создан пользователь роли `EXPERIMENTER` |
| 95 | N95 Register Approver | `200`, создан пользователь роли `APPROVER` |
| 95 | N95 Login Experimenter | `200`, получен `experimenterToken` |
| 95 | N95 Login Approver | `200`, получен `approverToken` |
| 95 | N95 List Metrics (Admin) + Pick Defaults | `200`, выбраны `target/aux/stop` метрики |
| 95 | N95 Create Approver Group for Experimenter | `200`, настроена группа аппрува |
| 95 | N95 Create Notification Channel (Telegram) | `201`, создан канал `TELEGRAM` или `SLACK_WEBHOOK` в зависимости от `notifyProvider` |
| 95 | N95 Create Notification Rule (Experiment Paused -> Telegram) | `201`, создано активное catch-all правило (без фильтров) |
| 95 | N95 Create Feature Flag | `201`, создан флаг для демо |
| 95 | N95 Create Experiment Draft | `201`, эксперимент в статусе `DRAFT` |
| 95 | N95 Submit Experiment for Approval | `204` |
| 95 | N95 Get Pending Approvals (Approver) | `200`, approval на текущий эксперимент есть в списке |
| 95 | N95 Approve Experiment | `200`, статус approval `APPROVED` |
| 95 | N95 Launch Experiment | `204`, эксперимент активирован |
| 95 | N95 Pause Experiment (Emit Notification Event) | `204`, сгенерировано событие `EXPERIMENT_PAUSED` |
| 95 | N95 Check Notifications History (eventually SENT) | `200`, в history есть dispatch со статусом `SENT` |
| 95 | N95 Cleanup: Delete Rule | `204` |
| 95 | N95 Cleanup: Delete Channel | `204` |
