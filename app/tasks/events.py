import asyncio
from typing import Any

from celery import shared_task

from app.core.db import AsyncSessionLocal
from app.services.event_service import EventService


async def flush_events(batch_data: dict[str, Any]) -> dict[str, Any]:
    """Обработать batch событий через EventService."""
    async with AsyncSessionLocal() as session:
        service = EventService(session)
        return await service.flush_events(batch_data)


@shared_task(name="flush_events_to_clickhouse", bind=True)
def flush_events_to_clickhouse(_self, batch_data: dict[str, Any]) -> dict[str, Any]:
    return asyncio.run(flush_events(batch_data))
