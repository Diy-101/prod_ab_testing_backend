from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification_dispatch import NotificationDispatch, NotificationDispatchStatus
from app.models.notification_event import NotificationEvent, NotificationEventType
from app.repositories.base import BaseRepository


class NotificationDispatchRepository(BaseRepository[NotificationDispatch]):
    def __init__(self, db: AsyncSession):
        super().__init__(NotificationDispatch, db)

    async def list_history(
        self,
        *,
        status: NotificationDispatchStatus | None = None,
        event_type: NotificationEventType | None = None,
        experiment_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[tuple[NotificationDispatch, NotificationEvent | None]]:
        stmt: Select[tuple[NotificationDispatch, NotificationEvent | None]] = (
            select(NotificationDispatch, NotificationEvent)
            .outerjoin(NotificationEvent, NotificationDispatch.event_id == NotificationEvent.id)
            .order_by(NotificationDispatch.created_at.desc())
            .offset(offset)
            .limit(limit)
        )

        if status:
            stmt = stmt.where(NotificationDispatch.status == status)
        if event_type:
            stmt = stmt.where(NotificationEvent.event_type == event_type)
        if experiment_id:
            stmt = stmt.where(NotificationEvent.experiment_id == experiment_id)

        result = await self.db.execute(stmt)
        return list(result.all())

    async def create_pending(
        self,
        *,
        event_id: str | None,
        rule_id: str,
        channel_id: str,
        message: str,
        dedup_key: str | None = None,
        bucket_start: datetime | None = None,
    ) -> NotificationDispatch:
        dispatch = NotificationDispatch(
            event_id=event_id,
            rule_id=rule_id,
            channel_id=channel_id,
            status=NotificationDispatchStatus.PENDING,
            attempt_count=0,
            message=message,
            dedup_key=dedup_key,
            bucket_start=bucket_start,
        )
        self.db.add(dispatch)
        await self.db.commit()
        await self.db.refresh(dispatch)
        return dispatch
