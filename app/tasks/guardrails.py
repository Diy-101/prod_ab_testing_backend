import asyncio
import logging
from collections.abc import Coroutine
from datetime import datetime, timedelta
from typing import Any

from celery import shared_task
from sqlalchemy import select

from app.core.db import AsyncSessionLocal
from app.models.experiment import Experiment, ExperimentStatus, ExperimentVersion
from app.models.guardrail import GuardrailAction, GuardrailTrigger
from app.models.metric import Metric, MetricType
from app.models.notification import Notification, NotificationType
from app.models.notification_event import NotificationEventType, NotificationSeverity
from app.schemas.report import FinalizeExperimentRequest
from app.services.guardrail_service import GuardrailService
from app.services.notification_service import NotificationService
from app.services.report_service import ReportService

logger = logging.getLogger(__name__)
_worker_loop: asyncio.AbstractEventLoop | None = None


def _run_in_worker_loop(coro: Coroutine[Any, Any, Any]) -> Any:
    global _worker_loop
    if _worker_loop is None or _worker_loop.is_closed():
        _worker_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_worker_loop)
    return _worker_loop.run_until_complete(coro)


async def check_guardrails_async() -> None:
    async with AsyncSessionLocal() as session:
        guardrail_service = GuardrailService(session)
        report_service = ReportService(session)
        notification_service = NotificationService(session)

        # 1. Получаем все активные эксперименты
        result = await session.execute(
            select(Experiment)
            .join(Experiment.current_version)
            .where(ExperimentVersion.status == ExperimentStatus.ACTIVE)
        )
        active_experiments = result.scalars().all()

        for experiment in active_experiments:
            try:
                # 2. Получаем guardrails для каждого
                guardrails = await guardrail_service.get_by_experiment(experiment.id)
                if not guardrails:
                    continue

                for guardrail in guardrails:
                    if not guardrail.is_active:
                        continue

                    metric = await session.get(Metric, guardrail.metric_id)
                    if not metric:
                        continue

                    end_ts = datetime.utcnow()
                    start_ts = end_ts - timedelta(minutes=guardrail.window_minutes)

                    rows = await report_service._execute_metric_query(
                        metric.clickhouse_query_template,
                        experiment.id,
                        start_ts,
                        end_ts,
                        include_bucket=False,
                        requires_exposure=metric.requires_exposure,
                        use_first_exposure_only=metric.use_first_exposure_only,
                        event_type_filter=metric.event_type_filter,
                    )

                    if not rows:
                        continue

                    values = []
                    for row in rows:
                        if metric.metric_type in (MetricType.RATIO, MetricType.PERCENTILE):
                            values.append(float(row.get("user_value", 0)))
                        else:
                            values.append(float(row.get("event_value", 0)))

                    if not values:
                        continue

                    if metric.higher_is_bad:
                        actual_value = max(values)
                        breached = actual_value >= guardrail.threshold
                    else:
                        actual_value = min(values)
                        breached = actual_value <= guardrail.threshold

                    if not breached:
                        continue

                    logger.warning(
                        f"Guardrail сработал для эксперимента {experiment.id}: {metric.name} превысил порог"
                    )

                    trigger = GuardrailTrigger(
                        guardrail_id=guardrail.id,
                        experiment_id=experiment.id,
                        metric_id=metric.id,
                        threshold=guardrail.threshold,
                        window_minutes=guardrail.window_minutes,
                        actual_value=actual_value,
                        action=guardrail.action,
                    )
                    session.add(trigger)
                    await session.commit()

                    # Фиксируем уведомление о срабатывании guardrail
                    notification = Notification(
                        type=NotificationType.GUARDRAIL,
                        experiment_id=experiment.id,
                        guardrail_trigger_id=trigger.id,
                        message=(
                            f"Guardrail сработал: {metric.name} = {actual_value} "
                            f"(порог {guardrail.threshold}), действие {guardrail.action}"
                        ),
                    )
                    session.add(notification)
                    await session.commit()
                    logger.info(
                        f"Создано уведомление {notification.id} для эксперимента {experiment.id}"
                    )
                    await notification_service.emit_event(
                        event_type=NotificationEventType.GUARDRAIL_TRIGGERED,
                        severity=NotificationSeverity.CRITICAL,
                        experiment_id=experiment.id,
                        flag_key=experiment.flag_key,
                        owner_id=experiment.created_by_id,
                        metric_name=metric.name,
                        payload={
                            "guardrail_id": guardrail.id,
                            "guardrail_trigger_id": trigger.id,
                            "threshold": guardrail.threshold,
                            "actual_value": actual_value,
                            "action": guardrail.action.value,
                        },
                    )

                    if guardrail.action == GuardrailAction.PAUSE:
                        experiment.current_version.status = ExperimentStatus.PAUSED
                        await session.commit()
                        await notification_service.emit_event(
                            event_type=NotificationEventType.GUARDRAIL_ACTION_APPLIED,
                            severity=NotificationSeverity.WARNING,
                            experiment_id=experiment.id,
                            flag_key=experiment.flag_key,
                            owner_id=experiment.created_by_id,
                            metric_name=metric.name,
                            payload={
                                "action": GuardrailAction.PAUSE.value,
                                "guardrail_trigger_id": trigger.id,
                            },
                        )
                    elif guardrail.action == GuardrailAction.ROLLBACK:
                        req = FinalizeExperimentRequest(
                            resolution="rollback",
                            reason=f"Guardrail breach: {metric.name} = {actual_value} (threshold {guardrail.threshold})",
                        )
                        await report_service.finalize_experiment(
                            experiment_id=experiment.id, request=req, user_id="SYSTEM"
                        )
                        await notification_service.emit_event(
                            event_type=NotificationEventType.GUARDRAIL_ACTION_APPLIED,
                            severity=NotificationSeverity.WARNING,
                            experiment_id=experiment.id,
                            flag_key=experiment.flag_key,
                            owner_id=experiment.created_by_id,
                            metric_name=metric.name,
                            payload={
                                "action": GuardrailAction.ROLLBACK.value,
                                "guardrail_trigger_id": trigger.id,
                            },
                        )
                    elif guardrail.action == GuardrailAction.ALERT:
                        await notification_service.emit_event(
                            event_type=NotificationEventType.GUARDRAIL_ACTION_APPLIED,
                            severity=NotificationSeverity.INFO,
                            experiment_id=experiment.id,
                            flag_key=experiment.flag_key,
                            owner_id=experiment.created_by_id,
                            metric_name=metric.name,
                            payload={
                                "action": GuardrailAction.ALERT.value,
                                "guardrail_trigger_id": trigger.id,
                            },
                        )

                    break

            except Exception as e:
                logger.error(
                    f"Ошибка при проверке guardrails для эксперимента {experiment.id}: {e}"
                )
                try:
                    await notification_service.emit_event(
                        event_type=NotificationEventType.GUARDRAIL_CHECK_ERROR,
                        severity=NotificationSeverity.WARNING,
                        experiment_id=experiment.id,
                        flag_key=experiment.flag_key,
                        owner_id=experiment.created_by_id,
                        payload={"error": str(e)},
                    )
                except Exception:
                    logger.exception("Ошибка при отправке GUARDRAIL_CHECK_ERROR уведомления")


@shared_task(name="check_all_guardrails")
def check_all_guardrails() -> str:
    _run_in_worker_loop(check_guardrails_async())
    return "Guardrails checked"
