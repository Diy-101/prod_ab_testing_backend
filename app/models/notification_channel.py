from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models.notification_rule import NotificationRule


class NotificationChannelType(StrEnum):
    SLACK_WEBHOOK = "SLACK_WEBHOOK"
    TELEGRAM = "TELEGRAM"


class NotificationChannel(Base):
    __tablename__ = "notification_channels"

    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    channel_type: Mapped[NotificationChannelType] = mapped_column(
        Enum(NotificationChannelType), nullable=False, index=True
    )
    destination: Mapped[str] = mapped_column(String(512), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    rules: Mapped[list["NotificationRule"]] = relationship(
        "NotificationRule",
        secondary="notification_rule_channels",
        back_populates="channels",
    )
