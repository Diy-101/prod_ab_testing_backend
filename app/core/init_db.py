from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.base import Base
from app.core.db import engine
from app.models import Experiment, FeatureFlag, Variant  # noqa: F401


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def drop_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


if __name__ == "__main__":
    import asyncio

    asyncio.run(init_db(engine))
    print("Database initialized successfully")
