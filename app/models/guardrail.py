from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models.metric import Metric


class GuardrailAction(StrEnum):
    PAUSE = "PAUSE"
    ROLLBACK = "ROLLBACK"
    ALERT = "ALERT"


class Guardrail(Base):
    __tablename__ = "guardrails"

    experiment_id: Mapped[str] = mapped_column(
        ForeignKey("experiments.id"), nullable=False, index=True
    )
    metric_id: Mapped[str] = mapped_column(ForeignKey("metrics.id"), nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    window_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[GuardrailAction] = mapped_column(Enum(GuardrailAction), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    metric: Mapped["Metric"] = relationship("Metric", foreign_keys=[metric_id])

    @property
    def metric_name(self) -> str | None:
        return self.metric.name if self.metric else None


class GuardrailTrigger(Base):
    __tablename__ = "guardrail_triggers"

    guardrail_id: Mapped[str] = mapped_column(ForeignKey("guardrails.id"), nullable=False)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"), nullable=False)
    metric_id: Mapped[str] = mapped_column(ForeignKey("metrics.id"), nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    window_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_value: Mapped[float] = mapped_column(Float, nullable=False)
    action: Mapped[GuardrailAction] = mapped_column(Enum(GuardrailAction), nullable=False)
    triggered_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )
