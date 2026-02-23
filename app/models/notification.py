from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base


class NotificationType(StrEnum):
    GUARDRAIL = "GUARDRAIL"


class Notification(Base):
    __tablename__ = "notifications"

    type: Mapped[NotificationType] = mapped_column(Enum(NotificationType), nullable=False)
    experiment_id: Mapped[str | None] = mapped_column(
        ForeignKey("experiments.id"), nullable=True, index=True
    )
    guardrail_trigger_id: Mapped[str | None] = mapped_column(
        ForeignKey("guardrail_triggers.id"), nullable=True, index=True
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
