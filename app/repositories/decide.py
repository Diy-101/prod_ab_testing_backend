from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.decide import Decision
from app.repositories.base import BaseRepository


class DecisionRepository(BaseRepository[Decision]):
    def __init__(self, db: AsyncSession):
        super().__init__(Decision, db)

    async def get_by_user_id(self, user_id: str) -> list[Decision]:
        """Получить все решения для пользователя."""
        result = await self.db.execute(select(Decision).where(Decision.user_id == user_id))
        return list(result.scalars().all())

    async def get_decision_by_id(self, id: str) -> Decision | None:
        """Получить решение по id."""
        result = await self.db.execute(select(Decision).where(Decision.id == id))
        return result.scalar_one_or_none()
