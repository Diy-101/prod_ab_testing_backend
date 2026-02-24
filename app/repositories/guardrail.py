from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.guardrail import Guardrail, GuardrailTrigger
from app.repositories.base import BaseRepository


class GuardrailRepository(BaseRepository[Guardrail]):
    def __init__(self, db: AsyncSession):
        super().__init__(Guardrail, db)

    async def get_with_metric(self, guardrail_id: str) -> Guardrail | None:
        result = await self.db.execute(
            select(Guardrail)
            .where(Guardrail.id == guardrail_id)
            .options(selectinload(Guardrail.metric))
        )
        return result.scalar_one_or_none()

    async def get_by_experiment_id(self, experiment_id: str) -> list[Guardrail]:
        result = await self.db.execute(
            select(Guardrail)
            .where(Guardrail.experiment_id == experiment_id)
            .options(selectinload(Guardrail.metric))
        )
        return list(result.scalars().all())

    async def get_triggers_by_experiment_id(self, experiment_id: str) -> list[GuardrailTrigger]:
        result = await self.db.execute(
            select(GuardrailTrigger)
            .where(GuardrailTrigger.experiment_id == experiment_id)
            .order_by(GuardrailTrigger.triggered_at.desc())
        )
        return list(result.scalars().all())
