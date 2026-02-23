from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.experiment import Experiment, ExperimentStatus, ExperimentVersion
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
            .join(Experiment.current_version)
            .where(
                Experiment.flag_key == flag_key,
                ExperimentVersion.status == ExperimentStatus.ACTIVE,
            )
            .options(
                selectinload(Experiment.current_version).selectinload(ExperimentVersion.variants),
                selectinload(Experiment.current_version).selectinload(
                    ExperimentVersion.other_metrics
                ),
                selectinload(Experiment.current_version).selectinload(
                    ExperimentVersion.stop_metrics
                ),
                selectinload(Experiment.current_version).selectinload(
                    ExperimentVersion.target_metric
                ),
            )
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_by_flag_key(self, flag_key: str) -> list[Experiment]:
        """Получить все эксперименты для флага (все статусы)."""
        result = await self.db.execute(
            select(Experiment)
            .where(Experiment.flag_key == flag_key)
            .options(
                selectinload(Experiment.current_version).selectinload(ExperimentVersion.variants),
                selectinload(Experiment.current_version).selectinload(
                    ExperimentVersion.other_metrics
                ),
                selectinload(Experiment.current_version).selectinload(
                    ExperimentVersion.stop_metrics
                ),
                selectinload(Experiment.current_version).selectinload(
                    ExperimentVersion.target_metric
                ),
            )
        )
        return list(result.scalars().all())

    async def has_active_for_flag(self, flag_key: str, exclude_id: str | None = None) -> bool:
        """Проверить, есть ли уже активный эксперимент для флага.

        Используется при запуске нового эксперимента, чтобы не допустить конфликта.
        """
        query = select(Experiment).where(Experiment.flag_key == flag_key)
        query = query.join(Experiment.current_version).where(
            ExperimentVersion.status.in_([ExperimentStatus.ACTIVE, ExperimentStatus.PAUSED])
        )
        if exclude_id:
            query = query.where(Experiment.id != exclude_id)

        result = await self.db.execute(query.limit(1))
        return result.scalar_one_or_none() is not None

    async def get_by_id(self, experiment_id: str) -> Experiment | None:
        """Получить эксперимент по ID"""
        result = await self.db.execute(
            select(Experiment)
            .options(
                selectinload(Experiment.current_version).selectinload(ExperimentVersion.variants),
                selectinload(Experiment.current_version).selectinload(
                    ExperimentVersion.other_metrics
                ),
                selectinload(Experiment.current_version).selectinload(
                    ExperimentVersion.stop_metrics
                ),
                selectinload(Experiment.current_version).selectinload(
                    ExperimentVersion.target_metric
                ),
            )
            .where(Experiment.id == experiment_id)
        )
        return result.scalar_one_or_none()

    async def list_all(self, flag_key: str | None = None) -> list[Experiment]:
        """Получить все эксперименты"""
        if flag_key:
            result = await self.db.execute(
                select(Experiment)
                .options(
                    selectinload(Experiment.current_version).selectinload(
                        ExperimentVersion.variants
                    ),
                    selectinload(Experiment.current_version).selectinload(
                        ExperimentVersion.other_metrics
                    ),
                    selectinload(Experiment.current_version).selectinload(
                        ExperimentVersion.stop_metrics
                    ),
                    selectinload(Experiment.current_version).selectinload(
                        ExperimentVersion.target_metric
                    ),
                )
                .where(Experiment.flag_key == flag_key)
            )
        else:
            result = await self.db.execute(
                select(Experiment).options(
                    selectinload(Experiment.current_version).selectinload(
                        ExperimentVersion.variants
                    ),
                    selectinload(Experiment.current_version).selectinload(
                        ExperimentVersion.other_metrics
                    ),
                    selectinload(Experiment.current_version).selectinload(
                        ExperimentVersion.stop_metrics
                    ),
                    selectinload(Experiment.current_version).selectinload(
                        ExperimentVersion.target_metric
                    ),
                )
            )
        return list(result.scalars().all())
