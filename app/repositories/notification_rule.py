from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.notification_rule import NotificationRule
from app.repositories.base import BaseRepository


class NotificationRuleRepository(BaseRepository[NotificationRule]):
    def __init__(self, db: AsyncSession):
        super().__init__(NotificationRule, db)

    async def get_by_name(self, name: str) -> NotificationRule | None:
        result = await self.db.execute(
            select(NotificationRule).where(NotificationRule.name == name)
        )
        return result.scalar_one_or_none()

    async def get_with_channels(self, rule_id: str) -> NotificationRule | None:
        result = await self.db.execute(
            select(NotificationRule)
            .where(NotificationRule.id == rule_id)
            .options(selectinload(NotificationRule.channels))
        )
        return result.scalar_one_or_none()

    async def list_with_channels(self) -> list[NotificationRule]:
        result = await self.db.execute(
            select(NotificationRule)
            .options(selectinload(NotificationRule.channels))
            .order_by(NotificationRule.name)
        )
        return list(result.scalars().all())

    async def list_active_with_channels(self) -> list[NotificationRule]:
        result = await self.db.execute(
            select(NotificationRule)
            .where(NotificationRule.is_active.is_(True))
            .options(selectinload(NotificationRule.channels))
            .order_by(NotificationRule.name)
        )
        return list(result.scalars().all())
