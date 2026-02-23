from typing import TypedDict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.base import Base
from app.core.config import settings
from app.core.db import AsyncSessionLocal, engine
from app.models import (  # noqa: F401
    EventType,
    Experiment,
    FeatureFlag,
    Metric,
    User,
    UserRole,
    Variant,
)
from app.models.metric import MetricType
from app.services.auth_service import AuthService


class DefaultMetric(TypedDict):
    name: str
    metric_type: MetricType
    higher_is_bad: bool
    requires_exposure: bool
    event_type_filter: list[str]
    use_first_exposure_only: bool
    query: str


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def seed_admin() -> None:
    async with AsyncSessionLocal() as session:
        existing = await session.execute(select(User).where(User.email == settings.ADMIN_EMAIL))
        if existing.scalar_one_or_none():
            return

        session.add(
            User(
                email=settings.ADMIN_EMAIL,
                hashed_password=AuthService.hash_password(settings.ADMIN_PASSWORD),
                role=UserRole.ADMIN,
                is_active=True,
            )
        )
        await session.commit()


async def seed_event_types() -> None:
    """Создать базовые типы событий (например, exposure) при первом запуске."""
    async with AsyncSessionLocal() as session:
        existing = await session.execute(select(EventType).where(EventType.key == "exposure"))
        if existing.scalar_one_or_none():
            return

        session.add(
            EventType(
                key="exposure",
                name="Экспозиция",
                description="Факт показа варианта пользователю",
                required_properties=[],
                requires_exposure=False,
                is_exposure=True,
                archived=False,
            )
        )
        await session.commit()


async def seed_default_metrics() -> None:
    """Создать базовые метрики из коробки, если их ещё нет."""
    defaults: list[DefaultMetric] = [
        {
            "name": "exposures",
            "metric_type": MetricType.COUNT,
            "higher_is_bad": False,
            "requires_exposure": False,
            "event_type_filter": ["exposure"],
            "use_first_exposure_only": False,
            "query": """
SELECT
  {{bucket}}
  variant_id,
  uniqExact(subject_id) AS user_value,
  count() AS event_value
FROM events
WHERE experiment_id = %(exp_id)s
  AND timestamp >= %(start)s
  AND timestamp < %(end)s
  {{conditions}}
GROUP BY variant_id {{bucket}}
""",
        },
        {
            "name": "conversions",
            "metric_type": MetricType.COUNT,
            "higher_is_bad": False,
            "requires_exposure": True,
            "event_type_filter": ["conversion"],
            "use_first_exposure_only": False,
            "query": """
SELECT
  {{bucket}}
  variant_id,
  uniqExact(subject_id) AS user_value,
  count() AS event_value
FROM events
WHERE experiment_id = %(exp_id)s
  AND timestamp >= %(start)s
  AND timestamp < %(end)s
  {{conditions}}
GROUP BY variant_id {{bucket}}
""",
        },
        {
            "name": "conversion_rate",
            "metric_type": MetricType.RATIO,
            "higher_is_bad": False,
            "requires_exposure": True,
            "event_type_filter": ["conversion"],
            "use_first_exposure_only": False,
            "query": """
SELECT
  {{bucket}}
  variant_id,
  uniqExact(subject_id) AS user_value,
  count() AS event_value
FROM events
WHERE experiment_id = %(exp_id)s
  AND timestamp >= %(start)s
  AND timestamp < %(end)s
  {{conditions}}
GROUP BY variant_id {{bucket}}
""",
        },
        {
            "name": "errors",
            "metric_type": MetricType.COUNT,
            "higher_is_bad": True,
            "requires_exposure": True,
            "event_type_filter": ["error"],
            "use_first_exposure_only": False,
            "query": """
SELECT
  {{bucket}}
  variant_id,
  uniqExact(subject_id) AS user_value,
  count() AS event_value
FROM events
WHERE experiment_id = %(exp_id)s
  AND timestamp >= %(start)s
  AND timestamp < %(end)s
  {{conditions}}
GROUP BY variant_id {{bucket}}
""",
        },
        {
            "name": "error_rate",
            "metric_type": MetricType.RATIO,
            "higher_is_bad": True,
            "requires_exposure": True,
            "event_type_filter": ["error"],
            "use_first_exposure_only": False,
            "query": """
SELECT
  {{bucket}}
  variant_id,
  uniqExact(subject_id) AS user_value,
  count() AS event_value
FROM events
WHERE experiment_id = %(exp_id)s
  AND timestamp >= %(start)s
  AND timestamp < %(end)s
  {{conditions}}
GROUP BY variant_id {{bucket}}
""",
        },
        {
            "name": "avg_latency_ms",
            "metric_type": MetricType.RATIO,
            "higher_is_bad": True,
            "requires_exposure": True,
            "event_type_filter": ["latency"],
            "use_first_exposure_only": False,
            "query": """
SELECT
  {{bucket}}
  variant_id,
  avg(toFloat64OrZero(JSONExtractFloat(properties, 'latency_ms'))) AS user_value,
  avg(toFloat64OrZero(JSONExtractFloat(properties, 'latency_ms'))) AS event_value
FROM events
WHERE experiment_id = %(exp_id)s
  AND timestamp >= %(start)s
  AND timestamp < %(end)s
  {{conditions}}
GROUP BY variant_id {{bucket}}
""",
        },
        {
            "name": "p95_latency_ms",
            "metric_type": MetricType.PERCENTILE,
            "higher_is_bad": True,
            "requires_exposure": True,
            "event_type_filter": ["latency"],
            "use_first_exposure_only": False,
            "query": """
SELECT
  {{bucket}}
  variant_id,
  quantileExact(0.95)(toFloat64OrZero(JSONExtractFloat(properties, 'latency_ms'))) AS user_value,
  quantileExact(0.95)(toFloat64OrZero(JSONExtractFloat(properties, 'latency_ms'))) AS event_value
FROM events
WHERE experiment_id = %(exp_id)s
  AND timestamp >= %(start)s
  AND timestamp < %(end)s
  {{conditions}}
GROUP BY variant_id {{bucket}}
""",
        },
    ]

    async with AsyncSessionLocal() as session:
        for item in defaults:
            existing = await session.execute(select(Metric).where(Metric.name == item["name"]))
            if existing.scalar_one_or_none():
                continue
            session.add(
                Metric(
                    name=item["name"],
                    metric_type=item["metric_type"],
                    clickhouse_query_template=item["query"].strip(),
                    higher_is_bad=item["higher_is_bad"],
                    requires_exposure=item["requires_exposure"],
                    use_first_exposure_only=item["use_first_exposure_only"],
                    event_type_filter=item["event_type_filter"],
                )
            )
        await session.commit()


async def drop_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


if __name__ == "__main__":
    import asyncio

    asyncio.run(init_db(engine))
    print("Database initialized successfully")
