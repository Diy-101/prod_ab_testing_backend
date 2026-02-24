from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification_event import NotificationEvent
from app.repositories.base import BaseRepository


class NotificationEventRepository(BaseRepository[NotificationEvent]):
    def __init__(self, db: AsyncSession):
        super().__init__(NotificationEvent, db)

    async def get_by_id(self, event_id: str) -> NotificationEvent | None:
        result = await self.db.execute(
            select(NotificationEvent).where(NotificationEvent.id == event_id)
        )
        return result.scalar_one_or_none()
