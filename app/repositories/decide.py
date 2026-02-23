from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.decide import Decision
from app.repositories.base import BaseRepository


class DecisionRepository(BaseRepository[Decision]):
    def __init__(self, db: AsyncSession):
        super().__init__(Decision, db)

    async def get_by_subject_id(self, subject_id: str) -> list[Decision]:
        """Получить все решения для субъекта."""
        result = await self.db.execute(select(Decision).where(Decision.subject_id == subject_id))
        return list(result.scalars().all())

    async def get_decision_by_id(self, id: str) -> Decision | None:
        """Получить решение по id."""
        result = await self.db.execute(select(Decision).where(Decision.id == id))
        return result.scalar_one_or_none()

    async def get_latest_decision(
        self,
        subject_id: str,
        flag_key: str,
        experiment_id: str | None,
        variant_id: str | None,
        is_default: bool,
    ) -> Decision | None:
        query = (
            select(Decision)
            .where(
                Decision.subject_id == subject_id,
                Decision.flag_key == flag_key,
                Decision.experiment_id == experiment_id,
                Decision.variant_id == variant_id,
                Decision.is_default == is_default,
            )
            .order_by(Decision.created_at.desc())
            .limit(1)
        )
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def count_experiment_decisions_since(self, subject_id: str, since: datetime) -> int:
        query = select(func.count()).where(
            Decision.subject_id == subject_id,
            Decision.experiment_id.isnot(None),
            Decision.created_at >= since,
        )
        result = await self.db.execute(query)
        return int(result.scalar_one() or 0)
