from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models import Experiment
    from app.models.user import User


class ApproverGroupToUser(Base):
    __tablename__ = "approver_group_to_users"
    approver_group_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("approver_groups.id"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), primary_key=True)


class ApproverGroup(Base):
    """Группа аппруверов для эксперимента.

    Определяет, кто может одобрять эксперименты конкретного экспериментатора
    и сколько одобрений требуется.
    """

    __tablename__ = "approver_groups"

    experiment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), unique=True, nullable=False, index=True
    )
    min_approvals_required: Mapped[int] = mapped_column(Integer, nullable=False)

    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    experiment: Mapped["Experiment"] = relationship(
        "Experiment", foreign_keys=[experiment_id], back_populates="approver_group"
    )
    approvers: Mapped[list["User"]] = relationship(
        "User", secondary="ApproverGroupToUser", back_populates="approver_groups"
    )
