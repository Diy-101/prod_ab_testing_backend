from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import app.utils.notification_dispatcher as dispatcher_module
import app.utils.notification_noise_control as noise_module
from app.models.notification_channel import NotificationChannelType
from app.models.notification_dispatch import NotificationDispatchStatus
from app.models.notification_event import NotificationEventType, NotificationSeverity
from app.models.notification_rule import NotificationSourceType
from app.schemas.notification import NotificationChannelCreate, NotificationRuleCreate
from app.services.notification_service import NotificationService
from app.utils.notification_dispatcher import NotificationDispatcher
from app.utils.notification_noise_control import NotificationNoiseControl

pytestmark = pytest.mark.asyncio


class FakeRedis:
    def __init__(self):
        self.data: dict[str, str] = {}

    async def set(self, key, value, nx=False, ex=None):
        if nx and key in self.data:
            return False
        self.data[key] = str(value)
        return True

    async def incr(self, key):
        current = int(self.data.get(key, "0")) + 1
        self.data[key] = str(current)
        return current

    async def expire(self, key, ttl):
        return True

    async def get(self, key):
        return self.data.get(key)

    async def delete(self, key):
        self.data.pop(key, None)
        return 1


async def test_rule_matching_by_source_and_event(async_db_session, create_admin):
    service = NotificationService(async_db_session)

    channel = await service.create_channel(
        NotificationChannelCreate(
            name="alerts",
            channel_type=NotificationChannelType.SLACK_WEBHOOK,
            destination="ops",
            is_active=True,
        ),
        user_id=create_admin.id,
    )

    await service.create_rule(
        NotificationRuleCreate(
            name="exp-start",
            source_type=NotificationSourceType.EXPERIMENT,
            source_value="exp-1",
            event_types=[NotificationEventType.EXPERIMENT_STARTED],
            severities=[NotificationSeverity.INFO],
            environments=["dev"],
            channel_ids=[channel.id],
        ),
        user_id=create_admin.id,
    )

    matched_event = await service.emit_event(
        event_type=NotificationEventType.EXPERIMENT_STARTED,
        severity=NotificationSeverity.INFO,
        experiment_id="exp-1",
        payload={"initiator": "test"},
        enqueue=False,
    )
    routes = await service.match_routes(matched_event)
    assert len(routes) == 1
    assert routes[0].channel.id == channel.id

    unmatched_event = await service.emit_event(
        event_type=NotificationEventType.EXPERIMENT_STARTED,
        severity=NotificationSeverity.INFO,
        experiment_id="exp-2",
        enqueue=False,
    )
    routes = await service.match_routes(unmatched_event)
    assert routes == []


async def test_noise_control_dedup_and_rate_limit(monkeypatch):
    fake_redis = FakeRedis()
    monkeypatch.setattr(noise_module, "get_redis", AsyncMock(return_value=fake_redis))

    noise = NotificationNoiseControl()
    now = datetime.utcnow()

    rule = SimpleNamespace(
        id="rule-1",
        dedup_window_seconds=600,
        rate_limit_count=3,
        rate_limit_window_seconds=900,
        grouping_enabled=True,
    )
    channel = SimpleNamespace(id="channel-1")
    event = SimpleNamespace(
        event_type=SimpleNamespace(value="GUARDRAIL_TRIGGERED"),
        severity=SimpleNamespace(value="CRITICAL"),
        experiment_id="exp-1",
        flag_key=None,
        owner_id=None,
        metric_name="error_rate",
        occurred_at=now,
    )

    first = await noise.evaluate(rule=rule, channel=channel, event=event)
    assert first.status is None

    duplicate = await noise.evaluate(rule=rule, channel=channel, event=event)
    assert duplicate.status == NotificationDispatchStatus.DROPPED_DEDUP

    rule.dedup_window_seconds = 0
    fake_redis.data.clear()
    outcomes = []
    for _ in range(4):
        outcomes.append(await noise.evaluate(rule=rule, channel=channel, event=event))

    assert outcomes[0].status is None
    assert outcomes[1].status is None
    assert outcomes[2].status is None
    assert outcomes[3].status == NotificationDispatchStatus.DROPPED_RATE_LIMIT
    assert outcomes[3].should_schedule_summary is True


async def test_dispatcher_retry_and_telegram_guard(async_db_session, monkeypatch):
    dispatcher = NotificationDispatcher(async_db_session)
    channel = SimpleNamespace(id="ch-1", channel_type=NotificationChannelType.SLACK_WEBHOOK)
    dispatch = SimpleNamespace(
        attempt_count=0,
        status=NotificationDispatchStatus.PENDING,
        provider_message_id=None,
        error=None,
        sent_at=None,
    )

    monkeypatch.setattr(
        dispatcher,
        "_send_to_channel",
        AsyncMock(side_effect=[RuntimeError("fail"), "42"]),
    )

    sent = await dispatcher._send_with_retry(
        channel=channel,
        message="hello",
        dispatch=dispatch,
        success_status=NotificationDispatchStatus.SENT,
    )
    assert sent is True
    assert dispatch.status == NotificationDispatchStatus.SENT
    assert dispatch.attempt_count == 2

    monkeypatch.setattr(
        dispatcher,
        "_send_to_channel",
        AsyncMock(side_effect=RuntimeError("always fail")),
    )
    dispatch2 = SimpleNamespace(
        attempt_count=0,
        status=NotificationDispatchStatus.PENDING,
        provider_message_id=None,
        error=None,
        sent_at=None,
    )
    sent = await dispatcher._send_with_retry(
        channel=channel,
        message="hello",
        dispatch=dispatch2,
        success_status=NotificationDispatchStatus.SENT,
    )
    assert sent is False
    assert dispatch2.status == NotificationDispatchStatus.FAILED

    monkeypatch.setattr(dispatcher_module.settings, "NOTIFY_TELEGRAM_BOT_TOKEN", "")
    with pytest.raises(RuntimeError, match="NOTIFY_TELEGRAM_BOT_TOKEN"):
        await dispatcher._send_to_telegram("12345", "msg", timeout_seconds=1)
