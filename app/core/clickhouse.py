from aiochclient import ChClient
from aiohttp import ClientSession

from app.core.config import settings

_clickhouse_client: ChClient | None = None
_clickhouse_session: ClientSession | None = None


async def get_clickhouse() -> ChClient:
    global _clickhouse_client, _clickhouse_session

    if _clickhouse_client is None:
        _clickhouse_session = ClientSession()
        _clickhouse_client = ChClient(
            _clickhouse_session,
            url=settings.CLICKHOUSE_URL,
        )

    return _clickhouse_client


async def close_clickhouse() -> None:
    global _clickhouse_client, _clickhouse_session

    if _clickhouse_client:
        await _clickhouse_client.close()

    if _clickhouse_session:
        await _clickhouse_session.close()

    _clickhouse_client = None
    _clickhouse_session = None


EVENTS_TABLE_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id String,
    decision_id String,
    event_type String,
    experiment_id UInt32,
    variant_id UInt32,
    subject_id String,
    timestamp DateTime,
    properties String
)
ENGINE = ReplacingMergeTree(timestamp)
ORDER BY (event_id)
"""


async def init_clickhouse() -> None:
    client = await get_clickhouse()
    await client.execute(EVENTS_TABLE_SCHEMA)
