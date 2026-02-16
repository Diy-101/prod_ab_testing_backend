from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feature_flag import FeatureFlag
from app.repositories.base import BaseRepository


class FeatureFlagRepository(BaseRepository[FeatureFlag]):
    def __init__(self, db: AsyncSession):
        super().__init__(FeatureFlag, db)

    async def get_by_key(self, key: str) -> FeatureFlag | None:
        result = await self.db.execute(select(FeatureFlag).where(FeatureFlag.key == key))
        return result.scalar_one_or_none()

    async def get_by_keys(self, keys: list[str]) -> list[FeatureFlag]:
        result = await self.db.execute(select(FeatureFlag).where(FeatureFlag.key.in_(keys)))
        return list(result.scalars().all())
