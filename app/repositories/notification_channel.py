from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification_channel import NotificationChannel
from app.repositories.base import BaseRepository


class NotificationChannelRepository(BaseRepository[NotificationChannel]):
    def __init__(self, db: AsyncSession):
        super().__init__(NotificationChannel, db)

    async def get_by_name(self, name: str) -> NotificationChannel | None:
        result = await self.db.execute(
            select(NotificationChannel).where(NotificationChannel.name == name)
        )
        return result.scalar_one_or_none()

    async def list_all(self) -> list[NotificationChannel]:
        result = await self.db.execute(
            select(NotificationChannel).order_by(NotificationChannel.name)
        )
        return list(result.scalars().all())
