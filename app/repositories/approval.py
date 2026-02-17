from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.approval import Approval, ApprovalStatus
from app.repositories.base import BaseRepository


class ApprovalRepository(BaseRepository[Approval]):
    def __init__(self, db: AsyncSession):
        super().__init__(Approval, db)

    async def get_by_experiment_id(self, experiment_id: str) -> list[Approval]:
        """Получить все одобрения для эксперимента."""
        result = await self.db.execute(
            select(Approval).where(Approval.experiment_id == experiment_id)
        )
        return list(result.scalars().all())

    async def get_by_experiment_and_approver(
        self, experiment_id: str, approver_id: str
    ) -> Approval | None:
        """Получить одобрение конкретного аппрувера для эксперимента."""
        result = await self.db.execute(
            select(Approval).where(
                Approval.experiment_id == experiment_id, Approval.approver_id == approver_id
            )
        )
        return result.scalar_one_or_none()

    async def count_approvals(self, experiment_id: str) -> int:
        """Подсчитать количество одобрений для эксперимента."""
        result = await self.db.execute(
            select(Approval).where(
                Approval.experiment_id == experiment_id,
                Approval.status == ApprovalStatus.APPROVED,
            )
        )
        return len(list(result.scalars().all()))

    async def get_pending_for_approver(self, approver_id: str) -> list[Approval]:
        """Получить все ожидающие одобрения для аппрувера."""
        result = await self.db.execute(
            select(Approval).where(
                Approval.approver_id == approver_id, Approval.status == ApprovalStatus.PENDING
            )
        )
        return list(result.scalars().all())
