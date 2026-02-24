from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models.notification_channel import NotificationChannel


notification_rule_channels = Table(
    "notification_rule_channels",
    Base.metadata,
    Column(
        "rule_id",
        String(36),
        ForeignKey("notification_rules.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "channel_id",
        String(36),
        ForeignKey("notification_channels.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class NotificationSourceType(StrEnum):
    EXPERIMENT = "EXPERIMENT"
    FLAG = "FLAG"
    OWNER = "OWNER"
    ALL = "ALL"


class NotificationRule(Base):
    __tablename__ = "notification_rules"

    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

    source_type: Mapped[NotificationSourceType] = mapped_column(
        Enum(NotificationSourceType), nullable=False, default=NotificationSourceType.ALL, index=True
    )
    source_value: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)

    event_types: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    severities: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    metric_names: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    environments: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    active_from_hour_utc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active_to_hour_utc: Mapped[int | None] = mapped_column(Integer, nullable=True)

    dedup_window_seconds: Mapped[int] = mapped_column(Integer, default=600, nullable=False)
    rate_limit_count: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    rate_limit_window_seconds: Mapped[int] = mapped_column(Integer, default=900, nullable=False)
    grouping_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    message_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    channels: Mapped[list["NotificationChannel"]] = relationship(
        "NotificationChannel",
        secondary=notification_rule_channels,
        back_populates="rules",
    )
