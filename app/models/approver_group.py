from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ARRAY, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class ApproverGroup(Base):
    """Группа аппруверов для экспериментатора.

    Определяет, кто может одобрять эксперименты конкретного экспериментатора
    и сколько одобрений требуется.
    """

    __tablename__ = "approver_groups"

    experimenter_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), unique=True, nullable=False, index=True
    )
    approver_ids: Mapped[list[str]] = mapped_column(ARRAY(String(36)), nullable=False, default=list)
    min_approvals_required: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    experimenter: Mapped["User"] = relationship("User", foreign_keys=[experimenter_id])
