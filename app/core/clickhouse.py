from aiochclient import ChClient
from aiohttp import ClientSession

from app.core.config import settings

_clickhouse_client: ChClient | None = None


async def get_clickhouse() -> ChClient:
    global _clickhouse_client
    if _clickhouse_client is None:
        session = ClientSession()
        _clickhouse_client = ChClient(session, url=settings.CLICKHOUSE_URL)
    return _clickhouse_client


async def close_clickhouse() -> None:
    global _clickhouse_client
    if _clickhouse_client is not None:
        await _clickhouse_client.close()
        _clickhouse_client = None


EVENTS_TABLE_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    decision_id String,
    event_type String,
    experiment_id UInt32,
    variant_id UInt32,
    subject_id String,
    timestamp DateTime,
    properties String
) ENGINE = MergeTree()
ORDER BY (experiment_id, timestamp)
PARTITION BY toYYYYMM(timestamp)
"""


async def init_clickhouse() -> None:
    client = await get_clickhouse()
    await client.execute(EVENTS_TABLE_SCHEMA)
