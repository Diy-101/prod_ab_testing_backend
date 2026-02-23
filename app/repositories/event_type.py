from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event_type import EventType
from app.repositories.base import BaseRepository


class EventTypeRepository(BaseRepository[EventType]):
    def __init__(self, db: AsyncSession):
        super().__init__(EventType, db)

    async def get_by_key(self, key: str) -> EventType | None:
        result = await self.db.execute(select(EventType).where(EventType.key == key))
        return result.scalar_one_or_none()
