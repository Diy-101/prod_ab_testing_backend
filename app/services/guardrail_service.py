from uuid import uuid4
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.guardrail import Guardrail
from app.repositories.experiment import ExperimentRepository
from app.repositories.guardrail import GuardrailRepository
from app.repositories.metric import MetricRepository
from app.schemas.guardrail import GuardrailCreate
from app.utils.logging_utils import log_event


class GuardrailService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.logger = logging.getLogger(__name__)
        self.guardrail_repo = GuardrailRepository(db)
        self.metric_repo = MetricRepository(db)
        self.experiment_repo = ExperimentRepository(db)

    async def create_guardrail(self, data: GuardrailCreate, user_id: str) -> Guardrail:
        _ = user_id
        log_event(
            self.logger,
            level=logging.INFO,
            event="guardrail.create_started",
            service="ab-api",
            experiment_id=data.experiment_id,
            metric_name=data.metric_name,
        )
        experiment = await self.experiment_repo.get_by_id(data.experiment_id)
        if not experiment or not experiment.current_version:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.EXPERIMENT_NOT_FOUND,
                message="Эксперимент не найден",
            )

        metric = await self.metric_repo.get_by_name(data.metric_name)
        if not metric:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.NOT_FOUND,
                message="Метрика не найдена",
            )

        allowed_metric_ids = {experiment.current_version.target_metric_id}
        allowed_metric_ids |= {m.id for m in experiment.current_version.other_metrics}
        allowed_metric_ids |= {m.id for m in experiment.current_version.stop_metrics}
        if metric.id not in allowed_metric_ids:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="Метрика не относится к каталогу метрик эксперимента",
            )

        guardrail = Guardrail(
            id=str(uuid4()),
            experiment_id=data.experiment_id,
            metric_id=metric.id,
            threshold=data.threshold,
            window_minutes=data.window_minutes,
            action=data.action,
            is_active=data.is_active,
        )
        created = await self.guardrail_repo.create(guardrail)
        loaded = await self.guardrail_repo.get_with_metric(created.id)
        log_event(
            self.logger,
            level=logging.INFO,
            event="guardrail.created",
            service="ab-api",
            guardrail_id=created.id,
            experiment_id=created.experiment_id,
            metric_id=created.metric_id,
            action=created.action,
        )
        return loaded if loaded else created

    async def get_by_experiment(self, experiment_id: str) -> list[Guardrail]:
        return await self.guardrail_repo.get_by_experiment_id(experiment_id)

    async def get_triggers_by_experiment(self, experiment_id: str):
        return await self.guardrail_repo.get_triggers_by_experiment_id(experiment_id)

    async def check_now(self) -> None:
        # Запускаем проверку синхронно из API для детерминированных демо/тестов.
        from app.tasks.guardrails import check_guardrails_async

        await check_guardrails_async()

    async def delete_guardrail(self, guardrail_id: str, user_id: str) -> None:
        _ = user_id
        guardrail = await self.guardrail_repo.get(guardrail_id)
        if not guardrail:
            raise ApiHTTPException(
                status_code=404, code=ErrorCode.NOT_FOUND, message="Guardrail не найден"
            )

        await self.guardrail_repo.delete(guardrail_id)
        log_event(
            self.logger,
            level=logging.INFO,
            event="guardrail.deleted",
            service="ab-api",
            guardrail_id=guardrail_id,
        )
