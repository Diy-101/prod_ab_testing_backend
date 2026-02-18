from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.experiment import Experiment, ExperimentStatus
from app.repositories.base import BaseRepository


class ExperimentRepository(BaseRepository[Experiment]):
    def __init__(self, db: AsyncSession):
        super().__init__(Experiment, db)

    async def get_active_by_flag_key(self, flag_key: str) -> Experiment | None:
        """Получить активный эксперимент для флага с загрузкой вариантов.

        Для одного флага одновременно может быть только один активный эксперимент.
        """
        result = await self.db.execute(
            select(Experiment)
            .where(
                Experiment.flag_key == flag_key,
                Experiment.status == ExperimentStatus.ACTIVE,
            )
            .options(selectinload(Experiment.variants))
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_by_flag_key(self, flag_key: str) -> list[Experiment]:
        """Получить все эксперименты для флага (все статусы)."""
        result = await self.db.execute(select(Experiment).where(Experiment.flag_key == flag_key))
        return list(result.scalars().all())

    async def has_active_for_flag(self, flag_key: str, exclude_id: str | None = None) -> bool:
        """Проверить, есть ли уже активный эксперимент для флага.

        Используется при запуске нового эксперимента, чтобы не допустить конфликта.
        """
        query = select(Experiment).where(
            Experiment.flag_key == flag_key,
            Experiment.status == ExperimentStatus.ACTIVE,
        )
        if exclude_id:
            query = query.where(Experiment.id != exclude_id)

        result = await self.db.execute(query.limit(1))
        return result.scalar_one_or_none() is not None
