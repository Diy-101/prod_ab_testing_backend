from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.metric import Metric
from app.repositories.metric import MetricRepository
from app.schemas.metric import MetricCreate, MetricResponse, MetricUpdate


class MetricService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.metric_repository = MetricRepository(db)

    async def create_metric(self, metric: MetricCreate) -> MetricResponse:
        metric_orm = Metric(
            name=metric.name,
            metric_type=metric.metric_type,
            clickhouse_query_template=metric.clickhouse_query_template,
            higher_is_bad=metric.higher_is_bad,
            requires_exposure=metric.requires_exposure,
            use_first_exposure_only=metric.use_first_exposure_only,
            event_type_filter=metric.event_type_filter,
        )
        await self.metric_repository.create_metric(metric_orm)
        return MetricResponse(
            id=str(metric_orm.id),
            name=metric.name,
            metric_type=metric.metric_type,
            clickhouse_query_template=metric.clickhouse_query_template,
            higher_is_bad=metric.higher_is_bad,
            requires_exposure=metric.requires_exposure,
            use_first_exposure_only=metric.use_first_exposure_only,
            event_type_filter=metric.event_type_filter,
            created_at=metric_orm.created_at,
        )

    async def get_metric_by_id(self, metric_id: str) -> MetricResponse:
        metric_orm = await self.metric_repository.get_metric_by_id(metric_id)
        if not metric_orm:
            raise ApiHTTPException(
                code=ErrorCode.NOT_FOUND,
                status_code=404,
                message=f"Метрика с {metric_id} не найдена ",
            )
        return MetricResponse(
            id=str(metric_orm.id),
            name=metric_orm.name,
            metric_type=metric_orm.metric_type,  # type: ignore
            clickhouse_query_template=metric_orm.clickhouse_query_template,
            higher_is_bad=metric_orm.higher_is_bad,
            requires_exposure=metric_orm.requires_exposure,
            use_first_exposure_only=metric_orm.use_first_exposure_only,
            event_type_filter=metric_orm.event_type_filter,
            created_at=metric_orm.created_at,
        )

    async def get_all_metrics(self) -> list[MetricResponse]:
        metric_orm = await self.metric_repository.get_all_metrics()
        return [
            MetricResponse(
                id=str(metric_orm.id),
                name=metric_orm.name,
                metric_type=metric_orm.metric_type,  # type: ignore
                clickhouse_query_template=metric_orm.clickhouse_query_template,
                higher_is_bad=metric_orm.higher_is_bad,
                requires_exposure=metric_orm.requires_exposure,
                use_first_exposure_only=metric_orm.use_first_exposure_only,
                event_type_filter=metric_orm.event_type_filter,
                created_at=metric_orm.created_at,
            )
            for metric_orm in metric_orm
        ]

    async def update_metric(self, metric_id: str, metric: MetricUpdate) -> MetricResponse:
        metric_orm = await self.metric_repository.get_metric_by_id(metric_id)
        if not metric_orm:
            raise ApiHTTPException(
                code=ErrorCode.NOT_FOUND,
                status_code=404,
                message=f"Метрика с {metric_id} не найдена ",
            )
        if metric.metric_type:
            metric_orm.metric_type = metric.metric_type
        if metric.clickhouse_query_template:
            metric_orm.clickhouse_query_template = metric.clickhouse_query_template
        if metric.higher_is_bad is not None:
            metric_orm.higher_is_bad = metric.higher_is_bad
        if metric.requires_exposure is not None:
            metric_orm.requires_exposure = metric.requires_exposure
        if metric.use_first_exposure_only is not None:
            metric_orm.use_first_exposure_only = metric.use_first_exposure_only
        if metric.event_type_filter is not None:
            metric_orm.event_type_filter = metric.event_type_filter
        await self.metric_repository.update_metric(metric_orm)
        return MetricResponse(
            id=str(metric_orm.id),
            name=metric_orm.name,
            metric_type=metric_orm.metric_type,  # type: ignore
            clickhouse_query_template=metric_orm.clickhouse_query_template,
            higher_is_bad=metric_orm.higher_is_bad,
            requires_exposure=metric_orm.requires_exposure,
            use_first_exposure_only=metric_orm.use_first_exposure_only,
            event_type_filter=metric_orm.event_type_filter,
            created_at=metric_orm.created_at,
        )

    async def delete_metric(self, metric_id: str) -> None:
        if await self.metric_repository.is_metric_used(metric_id):
            raise ApiHTTPException(
                code=ErrorCode.BAD_REQUEST,
                status_code=400,
                message="Метрика используется в экспериментах или гардрейлах",
            )
        await self.metric_repository.delete_metric(metric_id)
