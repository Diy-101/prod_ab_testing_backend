from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.experiment import (
    ExperimentVersion,
    experiment_version_other_metrics,
    experiment_version_stop_metrics,
)
from app.models.guardrail import Guardrail
from app.models.metric import Metric
from app.repositories.base import BaseRepository


class MetricRepository(BaseRepository[Metric]):
    def __init__(self, db: AsyncSession):
        super().__init__(Metric, db)

    async def create_metric(self, metric: Metric) -> Metric:
        self.db.add(metric)
        await self.db.commit()
        await self.db.refresh(metric)
        return metric

    async def get_metric_by_id(self, metric_id: str) -> Metric | None:
        result = await self.db.execute(select(Metric).where(Metric.id == metric_id))
        return result.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Metric | None:
        result = await self.db.execute(select(Metric).where(Metric.name == name))
        return result.scalar_one_or_none()

    async def get_all_metrics(self) -> list[Metric]:
        result = await self.db.execute(select(Metric))
        return list(result.scalars().all())

    async def update_metric(self, metric: Metric) -> Metric:
        self.db.add(metric)
        await self.db.commit()
        await self.db.refresh(metric)
        return metric

    async def delete_metric(self, metric_id: str) -> None:
        metric = await self.get_metric_by_id(metric_id)
        if not metric:
            raise ApiHTTPException(
                code=ErrorCode.NOT_FOUND,
                status_code=404,
                message=f"Метрика с {metric_id} не найдена ",
            )
        await self.db.delete(metric)
        await self.db.commit()

    async def is_metric_used(self, metric_id: str) -> bool:
        used_in_guardrails = await self.db.execute(
            select(exists().where(Guardrail.metric_id == metric_id))
        )
        if bool(used_in_guardrails.scalar()):
            return True

        used_as_target_metric = await self.db.execute(
            select(exists().where(ExperimentVersion.target_metric_id == metric_id))
        )
        if bool(used_as_target_metric.scalar()):
            return True

        used_as_other_metric = await self.db.execute(
            select(exists().where(experiment_version_other_metrics.c.metric_id == metric_id))
        )
        if bool(used_as_other_metric.scalar()):
            return True

        used_as_stop_metric = await self.db.execute(
            select(exists().where(experiment_version_stop_metrics.c.metric_id == metric_id))
        )
        return bool(used_as_stop_metric.scalar())
