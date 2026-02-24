import json
import logging
from collections.abc import Awaitable
from datetime import datetime, timedelta
from inspect import isawaitable
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clickhouse import get_clickhouse
from app.core.db import AsyncSessionLocal
from app.core.exceptions import ApiHTTPException, ErrorCode
from app.core.redis import get_redis
from app.models.decide import Decision
from app.models.event_type import EventType
from app.models.notification_event import NotificationEventType, NotificationSeverity
from app.repositories.event_type import EventTypeRepository
from app.schemas.event import (
    Event,
    EventBatch,
    EventError,
    EventTypeCreate,
    EventTypeResponse,
    EventTypeUpdate,
)
from app.services.notification_service import NotificationService
from app.utils.logging_utils import log_event


async def _await_if_needed[T](value: Awaitable[T] | T) -> T:
    if isawaitable(value):
        return await cast(Awaitable[T], value)
    return value


class EventService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.logger = logging.getLogger(__name__)
        self.event_type_repo = EventTypeRepository(db)

    async def flush_events(self, batch_data: dict[str, Any]) -> dict[str, Any]:
        batch = EventBatch.model_validate(batch_data)
        log_event(
            self.logger,
            level=logging.INFO,
            event="events.batch_received",
            service="ab-api",
            events_count=len(batch.events),
        )

        if not batch.events:
            return {"accepted": 0, "duplicates": 0, "rejected": 0, "errors": []}

        redis = await get_redis()
        dedup_ttl = int(timedelta(days=7).total_seconds())
        pending_ttl = dedup_ttl

        pipe = redis.pipeline()
        for ev in batch.events:
            pipe.set(f"event:{ev.event_id}", 1, ex=dedup_ttl, nx=True)

        results = await pipe.execute()

        new_events: list[Event] = []
        duplicates = 0
        rejected = 0
        errors: list[EventError] = []

        for ev, was_set in zip(batch.events, results, strict=False):
            if not was_set:
                duplicates += 1
                errors.append(EventError(event_id=ev.event_id, error="Duplicate event"))
            else:
                new_events.append(ev)

        if not new_events:
            return {"accepted": 0, "duplicates": duplicates, "rejected": 0, "errors": errors}

        event_type_keys = {ev.type for ev in new_events}
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(EventType).where(EventType.key.in_(event_type_keys))
            )
            event_types = {et.key: et for et in result.scalars()}

        exposure_types = {et.key for et in event_types.values() if et.is_exposure}
        exposure_in_batch = {
            ev.decision_id for ev in new_events if ev.type in exposure_types and ev.decision_id
        }

        filtered_events: list[tuple[Event, EventType]] = []
        for ev in new_events:
            event_type = event_types.get(ev.type)
            if not event_type or event_type.archived:
                rejected += 1
                errors.append(
                    EventError(event_id=ev.event_id, error="Unknown or archived event type")
                )
                continue
            if event_type.required_properties:
                missing = [p for p in event_type.required_properties if p not in ev.properties]
                if missing:
                    rejected += 1
                    errors.append(
                        EventError(
                            event_id=ev.event_id,
                            error=f"Missing required properties: {', '.join(missing)}",
                        )
                    )
                    continue
            if not ev.decision_id:
                rejected += 1
                errors.append(EventError(event_id=ev.event_id, error="decision_id is required"))
                continue
            filtered_events.append((ev, event_type))

        if not filtered_events:
            return {"accepted": 0, "duplicates": duplicates, "rejected": rejected, "errors": errors}

        decision_ids = {ev.decision_id for ev in new_events if ev.decision_id}
        valid_decisions: dict[str, Decision] = {}

        if decision_ids:
            async with AsyncSessionLocal() as session:
                decision_result = await session.execute(
                    select(Decision).where(Decision.id.in_(decision_ids))
                )
                valid_decisions = {d.id: d for d in decision_result.scalars()}

        rows: list[tuple[Any, ...]] = []
        pending_keys_to_delete: set[str] = set()
        accepted = 0

        def _normalize_timestamp_for_clickhouse(ts: datetime) -> str:
            return ts.strftime("%Y-%m-%d %H:%M:%S")

        def _build_row(ev: Event, decision: Decision | None, subject_id: str) -> tuple:
            return (
                ev.event_id,
                ev.decision_id or "",
                ev.type,
                (decision.experiment_id or "") if decision else "",
                (decision.variant_id or "") if decision else "",
                subject_id,
                _normalize_timestamp_for_clickhouse(ev.timestamp),
                json.dumps(ev.properties),
            )

        for ev, event_type in filtered_events:
            if ev.decision_id and ev.decision_id not in valid_decisions:
                rejected += 1
                errors.append(EventError(event_id=ev.event_id, error="Invalid decision_id"))
                continue

            decision_id = ev.decision_id
            if decision_id is None:
                continue
            decision = valid_decisions.get(decision_id)
            subject_id = ev.subject_id or (decision.subject_id if decision else None) or "unknown"

            exposure_key = f"exposure:{decision_id}"
            pending_key = f"pending:{decision_id}"

            if event_type.is_exposure:
                await redis.set(exposure_key, 1, ex=pending_ttl)
            elif event_type.requires_exposure:
                has_exposure = decision_id in exposure_in_batch or bool(
                    await _await_if_needed(redis.exists(exposure_key))
                )
                if not has_exposure:
                    await _await_if_needed(redis.rpush(pending_key, ev.model_dump_json()))
                    await redis.expire(pending_key, pending_ttl)
                    accepted += 1
                    continue

            rows.append(_build_row(ev, decision, subject_id))

            if event_type.is_exposure and pending_key not in pending_keys_to_delete:
                pending = await _await_if_needed(redis.lrange(pending_key, 0, -1))
                if pending:
                    pending_keys_to_delete.add(pending_key)
                    for raw in pending:
                        try:
                            ev_dict = json.loads(raw)
                        except Exception:
                            continue
                        try:
                            pending_event = Event.model_validate(ev_dict)
                        except Exception:
                            continue
                        pending_decision_id = pending_event.decision_id
                        pending_decision = (
                            valid_decisions.get(pending_decision_id)
                            if pending_decision_id
                            else None
                        )
                        pending_subject_id = (
                            pending_event.subject_id
                            or (pending_decision.subject_id if pending_decision else None)
                            or "unknown"
                        )
                        rows.append(_build_row(pending_event, pending_decision, pending_subject_id))

            accepted += 1

        if rows:
            try:
                ch = await get_clickhouse()
                await ch.execute("INSERT INTO events VALUES", *rows)
                if pending_keys_to_delete:
                    pending_cleanup = redis.pipeline()
                    for pending_key in pending_keys_to_delete:
                        pending_cleanup.delete(pending_key)
                    await pending_cleanup.execute()
            except Exception:
                log_event(
                    self.logger,
                    level=logging.ERROR,
                    event="events.insert_clickhouse_failed",
                    service="ab-api",
                    rows_count=len(rows),
                    exc_info=True,
                )
                rollback_pipe = redis.pipeline()
                for ev in new_events:
                    rollback_pipe.delete(f"event:{ev.event_id}")
                await rollback_pipe.execute()
                try:
                    failed_experiment_id = next(
                        (
                            decision.experiment_id
                            for decision in valid_decisions.values()
                            if decision.experiment_id
                        ),
                        None,
                    )
                    failed_flag_key = next(
                        (
                            decision.flag_key
                            for decision in valid_decisions.values()
                            if decision.flag_key
                        ),
                        None,
                    )
                    await NotificationService(self.db).emit_event(
                        event_type=NotificationEventType.EVENT_INGESTION_ERROR,
                        severity=NotificationSeverity.CRITICAL,
                        experiment_id=failed_experiment_id,
                        flag_key=failed_flag_key,
                        payload={
                            "rows_count": len(rows),
                            "events_count": len(new_events),
                            "error": "insert_clickhouse_failed",
                        },
                    )
                except Exception:
                    log_event(
                        self.logger,
                        level=logging.ERROR,
                        event="notification.emit_failed",
                        service="ab-api",
                        exc_info=True,
                    )
                raise
        result = {
            "accepted": accepted,
            "duplicates": duplicates,
            "rejected": rejected,
            "errors": errors,
        }
        log_event(
            self.logger,
            level=logging.INFO,
            event="events.batch_processed",
            service="ab-api",
            accepted=accepted,
            duplicates=duplicates,
            rejected=rejected,
            errors_count=len(errors),
        )
        return result

    async def process_batch(self, batch: EventBatch) -> dict:
        batch_data = batch.model_dump(mode="json")
        return await self.flush_events(batch_data)

    async def create_event_type(self, data: EventTypeCreate) -> EventTypeResponse:
        existing = await self.event_type_repo.get_by_key(data.key)
        if existing:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message=f"Event type with key '{data.key}' already exists",
            )

        event_type = EventType(
            key=data.key,
            name=data.name,
            description=data.description,
            required_properties=data.required_properties,
            requires_exposure=data.requires_exposure,
            is_exposure=data.is_exposure,
            archived=data.archived,
        )
        created = await self.event_type_repo.create(event_type)
        return EventTypeResponse.model_validate(created)

    async def update_event_type(self, key: str, data: EventTypeUpdate) -> EventTypeResponse:
        event_type = await self.event_type_repo.get_by_key(key)
        if not event_type:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.NOT_FOUND,
                message=f"Event type '{key}' not found",
            )

        if data.name is not None:
            event_type.name = data.name
        if data.description is not None:
            event_type.description = data.description
        if data.required_properties is not None:
            event_type.required_properties = data.required_properties
        if data.requires_exposure is not None:
            event_type.requires_exposure = data.requires_exposure
        if data.is_exposure is not None:
            event_type.is_exposure = data.is_exposure
        if data.archived is not None:
            event_type.archived = data.archived

        updated = await self.event_type_repo.update(event_type)
        return EventTypeResponse.model_validate(updated)

    async def archive_event_type(self, key: str) -> EventTypeResponse:
        return await self.update_event_type(key, EventTypeUpdate(archived=True))

    async def get_event_type(self, key: str) -> EventTypeResponse:
        event_type = await self.event_type_repo.get_by_key(key)
        if not event_type:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.NOT_FOUND,
                message=f"Event type '{key}' not found",
            )
        return EventTypeResponse.model_validate(event_type)

    async def list_event_types(self) -> list[EventTypeResponse]:
        items = await self.event_type_repo.get_all()
        return [EventTypeResponse.model_validate(item) for item in items]
