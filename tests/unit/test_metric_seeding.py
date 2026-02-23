import pytest

from app.core import init_db as init_db_module


class FakeResult:
    def __init__(self, exists: bool):
        self._exists = exists

    def scalar_one_or_none(self):
        return object() if self._exists else None


class FakeSession:
    def __init__(self, existing_names: set[str] | None = None, fail_execute: bool = False):
        self.added = []  # type: ignore
        self._exists = existing_names or set()
        self.fail_execute = fail_execute

    async def execute(self, _query):
        if self.fail_execute:
            raise RuntimeError("db error")
        # emulate per-metric lookup
        return FakeResult(False)

    def add(self, obj):
        self.added.append(obj)
        self._exists.add(obj.name)

    async def commit(self):
        return None


class FakeSessionCtx:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.asyncio
async def test_seed_default_metrics_creates_base_set(monkeypatch):
    session = FakeSession()

    def _session_factory():
        return FakeSessionCtx(session)

    monkeypatch.setattr(init_db_module, "AsyncSessionLocal", _session_factory)

    await init_db_module.seed_default_metrics()

    names = {m.name for m in session.added}
    assert "exposures" in names
    assert "conversions" in names
    assert "conversion_rate" in names
    assert "errors" in names
    assert "error_rate" in names
    assert "avg_latency_ms" in names
    assert "p95_latency_ms" in names


@pytest.mark.asyncio
async def test_seed_default_metrics_skips_existing(monkeypatch):
    session = FakeSession()
    exists_flags = iter([True, False, False, True, False, False, False])

    async def execute_with_existing(_query):
        return FakeResult(next(exists_flags))

    session.execute = execute_with_existing  # type: ignore

    def _session_factory():
        return FakeSessionCtx(session)

    monkeypatch.setattr(init_db_module, "AsyncSessionLocal", _session_factory)

    await init_db_module.seed_default_metrics()

    names = {m.name for m in session.added}
    assert "exposures" not in names
    assert "errors" not in names
    assert "conversions" in names
    assert "conversion_rate" in names
    assert "error_rate" in names
    assert "avg_latency_ms" in names
    assert "p95_latency_ms" in names


@pytest.mark.asyncio
async def test_seed_default_metrics_db_error(monkeypatch):
    session = FakeSession(fail_execute=True)

    def _session_factory():
        return FakeSessionCtx(session)

    monkeypatch.setattr(init_db_module, "AsyncSessionLocal", _session_factory)

    with pytest.raises(RuntimeError):
        await init_db_module.seed_default_metrics()
