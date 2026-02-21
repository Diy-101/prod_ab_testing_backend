from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Column, ForeignKey, Integer, String, Table
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models.user import User


approver_group_users = Table(
    "approver_group_users",
    Base.metadata,
    Column("approver_group_id", ForeignKey("approver_groups.id"), primary_key=True),
    Column("user_id", ForeignKey("users.id"), primary_key=True),
)


class ApproverGroup(Base):
    """Группа аппруверов для эксперимента.

    Определяет, кто может одобрять эксперименты конкретного экспериментатора
    и сколько одобрений требуется.
    """

    __tablename__ = "approver_groups"

    experimenter_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), unique=True, nullable=False, index=True
    )
    min_approvals_required: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    experimenter: Mapped["User"] = relationship("User", foreign_keys=[experimenter_id])
    approvers: Mapped[list["User"]] = relationship(
        "User", secondary=approver_group_users, back_populates="approver_groups"
    )
