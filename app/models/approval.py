from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models.experiment import Experiment
    from app.models.user import User


class ApprovalStatus(StrEnum):
    """Статус одобрения эксперимента."""

    PENDING = "PENDING"  # Ожидает решения
    APPROVED = "APPROVED"  # Одобрено
    REJECTED = "REJECTED"  # Отклонено


class Approval(Base):
    """Запись об одобрении/отклонении эксперимента аппрувером."""

    __tablename__ = "approvals"

    experiment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("experiments.id"), nullable=False, index=True
    )
    approver_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )
    status: Mapped[ApprovalStatus] = mapped_column(
        Enum(ApprovalStatus), default=ApprovalStatus.PENDING, nullable=False
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    approver: Mapped["User"] = relationship("User", foreign_keys=[approver_id])
    experiment: Mapped["Experiment"] = relationship("Experiment", foreign_keys=[experiment_id])
