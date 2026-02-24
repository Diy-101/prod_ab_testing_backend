import asyncio
from collections.abc import Coroutine
from typing import Any

from celery import shared_task

from app.core.db import AsyncSessionLocal
from app.utils.notification_dispatcher import NotificationDispatcher

_worker_loop: asyncio.AbstractEventLoop | None = None


def _run_in_worker_loop(coro: Coroutine[Any, Any, Any]) -> None:
    global _worker_loop
    if _worker_loop is None or _worker_loop.is_closed():
        _worker_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_worker_loop)
    _worker_loop.run_until_complete(coro)


async def dispatch_notification_event_async(event_id: str) -> None:
    async with AsyncSessionLocal() as session:
        dispatcher = NotificationDispatcher(session)
        await dispatcher.dispatch_event(event_id)


@shared_task(name="dispatch_notification_event", bind=True)
def dispatch_notification_event(_self, event_id: str) -> None:
    _run_in_worker_loop(dispatch_notification_event_async(event_id))


async def send_rate_limited_summary_async(
    *,
    rule_id: str,
    channel_id: str,
    bucket_start_epoch: int,
) -> None:
    async with AsyncSessionLocal() as session:
        dispatcher = NotificationDispatcher(session)
        await dispatcher.send_rate_limited_summary(
            rule_id=rule_id,
            channel_id=channel_id,
            bucket_start_epoch=bucket_start_epoch,
        )


@shared_task(name="send_rate_limited_summary", bind=True)
def send_rate_limited_summary(
    _self,
    *,
    rule_id: str,
    channel_id: str,
    bucket_start_epoch: int,
) -> None:
    _run_in_worker_loop(
        send_rate_limited_summary_async(
            rule_id=rule_id,
            channel_id=channel_id,
            bucket_start_epoch=bucket_start_epoch,
        )
    )
