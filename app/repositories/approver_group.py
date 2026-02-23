from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.approver_group import ApproverGroup
from app.repositories.base import BaseRepository


class ApproverGroupRepository(BaseRepository[ApproverGroup]):
    def __init__(self, db: AsyncSession):
        super().__init__(ApproverGroup, db)

    async def get_by_experimenter_id(self, experimenter_id: str) -> ApproverGroup | None:
        """Получить группу аппруверов для экспериментатора."""
        result = await self.db.execute(
            select(ApproverGroup)
            .options(selectinload(ApproverGroup.approvers))
            .where(ApproverGroup.experimenter_id == experimenter_id)
        )
        return result.scalar_one_or_none()

    async def get(self, group_id: str) -> ApproverGroup | None:
        """Получить группу аппруверов по ID."""
        result = await self.db.execute(
            select(ApproverGroup)
            .options(selectinload(ApproverGroup.approvers))
            .where(ApproverGroup.id == group_id)
        )
        return result.scalar_one_or_none()
