from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

import app.services.event_service as event_service_module
from app.schemas.event import Event, EventBatch
from app.services.event_service import EventService


class FakeRedis:
    def __init__(self):
        self.store: dict[str, Any] = {}
        self.lists: dict[str, list[str]] = {}

    def pipeline(self):
        return FakePipeline(self)

    async def set(self, key: str, value: Any, ex: int | None = None, nx: bool = False):
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True

    async def exists(self, key: str) -> int:
        return 1 if key in self.store else 0

    async def rpush(self, key: str, value: str):
        self.lists.setdefault(key, []).append(value)

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        items = self.lists.get(key, [])
        if end == -1:
            return items[start:]
        return items[start : end + 1]

    async def delete(self, key: str):
        self.store.pop(key, None)
        self.lists.pop(key, None)

    async def expire(self, key: str, ttl: int):
        return True


class FakePipeline:
    def __init__(self, redis: FakeRedis):
        self.redis = redis
        self.ops: list[tuple[str, Any]] = []

    def set(self, key: str, value: Any, ex: int | None = None, nx: bool = False):
        self.ops.append((key, (value, ex, nx)))
        return self

    async def execute(self):
        results = []
        for key, (value, ex, nx) in self.ops:
            results.append(await self.redis.set(key, value, ex=ex, nx=nx))
        return results


class FakeClickhouse:
    def __init__(self):
        self.rows: list[tuple] = []

    async def execute(self, query: str, *rows):
        if query.startswith("INSERT INTO events"):
            self.rows.extend(rows)
        return []


class FakeScalars:
    def __init__(self, items):
        self._items = items

    def __iter__(self):
        return iter(self._items)


class FakeResult:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        return FakeScalars(self._items)


class FakeSession:
    def __init__(self, items):
        self.items = items

    async def execute(self, _query):
        return FakeResult(self.items)


class FakeSessionCtx:
    def __init__(self, items):
        self.session = FakeSession(items)

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _patch_deps(monkeypatch, event_types, decisions, redis, clickhouse):
    monkeypatch.setattr(event_service_module, "get_redis", AsyncMock(return_value=redis))
    monkeypatch.setattr(event_service_module, "get_clickhouse", AsyncMock(return_value=clickhouse))

    session_calls = {"count": 0}

    def _session_factory():
        session_calls["count"] += 1
        if session_calls["count"] % 2 == 1:
            return FakeSessionCtx(event_types)
        return FakeSessionCtx(decisions)

    monkeypatch.setattr(event_service_module, "AsyncSessionLocal", _session_factory)


def _service() -> EventService:
    return EventService(AsyncMock())


@pytest.mark.asyncio
async def test_duplicates_and_rejections(monkeypatch):
    redis = FakeRedis()
    clickhouse = FakeClickhouse()
    event_types = [
        SimpleNamespace(
            id="et-1",
            key="exposure",
            required_properties=[],
            requires_exposure=False,
            is_exposure=True,
            archived=False,
        )
    ]
    decisions = [
        SimpleNamespace(id="dec-1", experiment_id="exp-1", variant_id="v1", subject_id="u1")
    ]

    _patch_deps(monkeypatch, event_types, decisions, redis, clickhouse)

    now = datetime.utcnow()
    batch = EventBatch(
        events=[
            Event(event_id="e1", decision_id="dec-1", type="exposure", timestamp=now),
            Event(event_id="e1", decision_id="dec-1", type="exposure", timestamp=now),
            Event(event_id="e2", decision_id="dec-1", type="unknown", timestamp=now),
        ]
    )

    result = await _service().flush_events(batch.model_dump(mode="json"))

    assert result["accepted"] == 1
    assert result["duplicates"] == 1
    assert result["rejected"] == 1
    assert len(clickhouse.rows) == 1


@pytest.mark.asyncio
async def test_requires_exposure_pending_then_release(monkeypatch):
    redis = FakeRedis()
    clickhouse = FakeClickhouse()
    event_types = [
        SimpleNamespace(
            id="et-1",
            key="exposure",
            required_properties=[],
            requires_exposure=False,
            is_exposure=True,
            archived=False,
        ),
        SimpleNamespace(
            id="et-2",
            key="click",
            required_properties=[],
            requires_exposure=True,
            is_exposure=False,
            archived=False,
        ),
    ]
    decisions = [
        SimpleNamespace(id="dec-1", experiment_id="exp-1", variant_id="v1", subject_id="u1")
    ]

    _patch_deps(monkeypatch, event_types, decisions, redis, clickhouse)

    now = datetime.utcnow()
    click_batch = EventBatch(
        events=[
            Event(event_id="c1", decision_id="dec-1", type="click", timestamp=now),
        ]
    )
    result1 = await _service().flush_events(click_batch.model_dump(mode="json"))
    assert result1["accepted"] == 1
    assert len(clickhouse.rows) == 0

    exposure_batch = EventBatch(
        events=[Event(event_id="x1", decision_id="dec-1", type="exposure", timestamp=now)]
    )
    result2 = await _service().flush_events(exposure_batch.model_dump(mode="json"))

    assert result2["accepted"] == 1
    assert len(clickhouse.rows) == 2
    assert {row[0] for row in clickhouse.rows} == {"c1", "x1"}


@pytest.mark.asyncio
async def test_missing_decision_id_rejected(monkeypatch):
    redis = FakeRedis()
    clickhouse = FakeClickhouse()
    event_types = [
        SimpleNamespace(
            id="et-1",
            key="exposure",
            required_properties=[],
            requires_exposure=False,
            is_exposure=True,
            archived=False,
        )
    ]
    decisions = []  # type: ignore

    _patch_deps(monkeypatch, event_types, decisions, redis, clickhouse)

    now = datetime.utcnow()
    batch = EventBatch(
        events=[Event(event_id="e1", decision_id=None, type="exposure", timestamp=now)]
    )
    result = await _service().flush_events(batch.model_dump(mode="json"))

    assert result["accepted"] == 0
    assert result["rejected"] == 1
    assert len(clickhouse.rows) == 0


@pytest.mark.asyncio
async def test_required_properties_validation(monkeypatch):
    redis = FakeRedis()
    clickhouse = FakeClickhouse()
    event_types = [
        SimpleNamespace(
            id="et-1",
            key="purchase",
            required_properties=["order_id", "price"],
            requires_exposure=False,
            is_exposure=False,
            archived=False,
        )
    ]
    decisions = [
        SimpleNamespace(id="dec-1", experiment_id="exp-1", variant_id="v1", subject_id="u1")
    ]

    _patch_deps(monkeypatch, event_types, decisions, redis, clickhouse)

    now = datetime.utcnow()
    batch = EventBatch(
        events=[
            Event(
                event_id="e1",
                decision_id="dec-1",
                type="purchase",
                timestamp=now,
                properties={"order_id": "o1"},
            )
        ]
    )
    result = await _service().flush_events(batch.model_dump(mode="json"))

    assert result["accepted"] == 0
    assert result["rejected"] == 1
    assert len(clickhouse.rows) == 0


@pytest.mark.asyncio
async def test_invalid_decision_id_rejected(monkeypatch):
    redis = FakeRedis()
    clickhouse = FakeClickhouse()
    event_types = [
        SimpleNamespace(
            id="et-1",
            key="exposure",
            required_properties=[],
            requires_exposure=False,
            is_exposure=True,
            archived=False,
        )
    ]
    decisions = []  # type: ignore

    _patch_deps(monkeypatch, event_types, decisions, redis, clickhouse)

    now = datetime.utcnow()
    batch = EventBatch(
        events=[Event(event_id="e1", decision_id="missing", type="exposure", timestamp=now)]
    )
    result = await _service().flush_events(batch.model_dump(mode="json"))

    assert result["accepted"] == 0
    assert result["rejected"] == 1
    assert len(clickhouse.rows) == 0
