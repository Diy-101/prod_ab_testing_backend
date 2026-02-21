import json

from celery import shared_task
from sqlalchemy import select

from app.core.clickhouse import get_clickhouse
from app.core.db import AsyncSessionLocal
from app.core.redis import get_redis
from app.models.decide import Decision
from app.schemas.event import EventBatch, EventError


async def flush_events(batch_data: dict) -> dict:
    batch = EventBatch.model_validate(batch_data)

    if not batch.events:
        return {"accepted": 0, "failed": 0, "errors": []}

    redis = await get_redis()

    # ---------- Проверка дубликатов ----------
    pipe = redis.pipeline()
    for ev in batch.events:
        pipe.set(f"event:{ev.event_id}", 1, ex=86400, nx=True)

    results = await pipe.execute()

    new_events = []
    failed = 0
    errors = []

    for ev, was_set in zip(batch.events, results):
        if not was_set:
            failed += 1
            errors.append(EventError(event_id=ev.event_id, error="Duplicate event"))
        else:
            new_events.append(ev)

    if not new_events:
        return {"accepted": 0, "failed": failed, "errors": errors}

    # ---------- Валидация решений ----------
    decision_ids = {ev.decision_id for ev in new_events if ev.decision_id}
    valid_decisions = {}

    if decision_ids:
        async with AsyncSessionLocal() as session:
            result = await session.execute(select(Decision).where(Decision.id.in_(decision_ids)))
            valid_decisions = {d.id: d for d in result.scalars()}

    # ---------- Подготовка строк ----------
    rows = []
    accepted = 0

    for ev in new_events:
        if ev.decision_id and ev.decision_id not in valid_decisions:
            failed += 1
            errors.append(EventError(event_id=ev.event_id, error="Invalid decision_id"))
            continue

        decision = valid_decisions.get(ev.decision_id)  # type: ignore

        subject_id = ev.subject_id or (decision.subject_id if decision else None) or "unknown"

        rows.append(
            (
                ev.event_id,
                ev.decision_id or "",
                ev.type,
                decision.experiment_id if decision else 0,
                decision.variant_id if decision else 0,
                subject_id,
                ev.timestamp,
                json.dumps(ev.properties),
            )
        )

        accepted += 1

    # ---------- Вставка в ClickHouse ----------
    if rows:
        try:
            ch = await get_clickhouse()
            await ch.execute("INSERT INTO events VALUES", *rows)
        except Exception:
            # CRITICAL: rollback redis keys
            rollback_pipe = redis.pipeline()
            for ev in new_events:
                rollback_pipe.delete(f"event:{ev.event_id}")
            await rollback_pipe.execute()
            raise

    return {"accepted": accepted, "failed": failed, "errors": errors}


@shared_task(name="flush_events_to_clickhouse", bind=True)
def flush_events_to_clickhouse(self, batch_data: dict) -> dict:
    import asyncio

    return asyncio.run(flush_events(batch_data))
