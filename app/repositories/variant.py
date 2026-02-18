from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.experiment import Variant
from app.repositories.base import BaseRepository


class VariantRepository(BaseRepository[Variant]):
    def __init__(self, db: AsyncSession):
        super().__init__(Variant, db)

    async def get_by_experiment_id(self, experiment_id: str) -> list[Variant]:
        """Получить все варианты эксперимента."""
        result = await self.db.execute(
            select(Variant).where(Variant.experiment_id == experiment_id)
        )
        return list(result.scalars().all())
