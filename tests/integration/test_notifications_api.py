from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification_dispatch import NotificationDispatch, NotificationDispatchStatus
from app.models.notification_event import (
    NotificationEvent,
    NotificationEventType,
    NotificationSeverity,
)
from app.models.user import User

pytestmark = pytest.mark.asyncio


async def test_notifications_channels_rules_and_history(
    test_client: AsyncClient,
    async_db_session: AsyncSession,
    create_admin: User,
):
    create_channel_payload = {
        "name": "alerts-main",
        "channel_type": "SLACK_WEBHOOK",
        "destination": "ops",
        "is_active": True,
    }
    channel_resp = await test_client.post(
        "/api/v1/notifications/channels", json=create_channel_payload
    )
    assert channel_resp.status_code == 201
    channel_id = channel_resp.json()["id"]

    list_channels_resp = await test_client.get("/api/v1/notifications/channels")
    assert list_channels_resp.status_code == 200
    assert len(list_channels_resp.json()) == 1

    update_channel_resp = await test_client.put(
        f"/api/v1/notifications/channels/{channel_id}",
        json={"destination": "ops-updated"},
    )
    assert update_channel_resp.status_code == 200
    assert update_channel_resp.json()["destination"] == "ops-updated"

    create_rule_payload = {
        "name": "guardrail-critical",
        "is_active": True,
        "source_type": "ALL",
        "event_types": [],
        "severities": [],
        "metric_names": [],
        "environments": [],
        "dedup_window_seconds": 600,
        "rate_limit_count": 3,
        "rate_limit_window_seconds": 900,
        "grouping_enabled": True,
        "message_template": "{event_type}:{experiment_id}",
        "channel_ids": [channel_id],
    }
    rule_resp = await test_client.post("/api/v1/notifications/rules", json=create_rule_payload)
    assert rule_resp.status_code == 201
    rule_id = rule_resp.json()["id"]

    get_rule_resp = await test_client.get(f"/api/v1/notifications/rules/{rule_id}")
    assert get_rule_resp.status_code == 200
    assert get_rule_resp.json()["channel_ids"] == [channel_id]

    event = NotificationEvent(
        event_type=NotificationEventType.GUARDRAIL_TRIGGERED,
        severity=NotificationSeverity.CRITICAL,
        experiment_id="exp-1",
        flag_key="flag-1",
        owner_id=create_admin.id,
        metric_name="error_rate",
        environment="dev",
        payload={"test": True},
    )
    async_db_session.add(event)
    await async_db_session.commit()
    await async_db_session.refresh(event)

    dispatch = NotificationDispatch(
        event_id=event.id,
        rule_id=rule_id,
        channel_id=channel_id,
        status=NotificationDispatchStatus.SENT,
        attempt_count=1,
        message="Guardrail triggered",
    )
    async_db_session.add(dispatch)
    await async_db_session.commit()

    history_resp = await test_client.get("/api/v1/notifications/history")
    assert history_resp.status_code == 200
    history = history_resp.json()["items"]
    assert len(history) >= 1
    assert any(item["event_type"] == "GUARDRAIL_TRIGGERED" for item in history)

    filtered_history = await test_client.get(
        "/api/v1/notifications/history",
        params={"event_type": "GUARDRAIL_TRIGGERED", "experiment_id": "exp-1"},
    )
    assert filtered_history.status_code == 200
    assert len(filtered_history.json()["items"]) >= 1

    delete_rule_resp = await test_client.delete(f"/api/v1/notifications/rules/{rule_id}")
    assert delete_rule_resp.status_code == 204

    delete_channel_resp = await test_client.delete(f"/api/v1/notifications/channels/{channel_id}")
    assert delete_channel_resp.status_code == 204


async def test_telegram_channel_requires_valid_chat_id(
    test_client: AsyncClient,
) -> None:
    create_invalid = await test_client.post(
        "/api/v1/notifications/channels",
        json={
            "name": "tg-invalid",
            "channel_type": "TELEGRAM",
            "destination": "not-a-chat-id",
            "is_active": True,
        },
    )
    assert create_invalid.status_code == 422

    create_valid = await test_client.post(
        "/api/v1/notifications/channels",
        json={
            "name": "tg-valid",
            "channel_type": "TELEGRAM",
            "destination": "-1001234567890",
            "is_active": True,
        },
    )
    assert create_valid.status_code == 201
    channel_id = create_valid.json()["id"]

    update_invalid = await test_client.put(
        f"/api/v1/notifications/channels/{channel_id}",
        json={"destination": "invalid"},
    )
    assert update_invalid.status_code == 400
