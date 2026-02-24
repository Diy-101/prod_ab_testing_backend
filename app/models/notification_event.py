from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, DateTime, Enum, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base


class NotificationEventType(StrEnum):
    EXPERIMENT_STARTED = "EXPERIMENT_STARTED"
    EXPERIMENT_PAUSED = "EXPERIMENT_PAUSED"
    EXPERIMENT_RESUMED = "EXPERIMENT_RESUMED"
    EXPERIMENT_FINISHED = "EXPERIMENT_FINISHED"
    GUARDRAIL_TRIGGERED = "GUARDRAIL_TRIGGERED"
    GUARDRAIL_ACTION_APPLIED = "GUARDRAIL_ACTION_APPLIED"
    EVENT_INGESTION_ERROR = "EVENT_INGESTION_ERROR"
    GUARDRAIL_CHECK_ERROR = "GUARDRAIL_CHECK_ERROR"
    DELIVERY_ERROR = "DELIVERY_ERROR"


class NotificationSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class NotificationEvent(Base):
    __tablename__ = "notification_events"

    event_type: Mapped[NotificationEventType] = mapped_column(
        Enum(NotificationEventType), nullable=False, index=True
    )
    severity: Mapped[NotificationSeverity] = mapped_column(
        Enum(NotificationSeverity), nullable=False, default=NotificationSeverity.INFO, index=True
    )
    experiment_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    flag_key: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    owner_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    metric_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    environment: Mapped[str] = mapped_column(String(64), nullable=False, default="dev", index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
