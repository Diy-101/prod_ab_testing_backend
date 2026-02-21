from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base
from app.models.approver_group import ApproverGroupToUser

if TYPE_CHECKING:
    from app.models.approver_group import ApproverGroup

if TYPE_CHECKING:
    from app.models.approver_group import ApproverGroup


class UserRole(StrEnum):
    """Роли пользователей в системе A/B тестирования."""

    ADMIN = "ADMIN"  # Полный доступ к системе
    EXPERIMENTER = "EXPERIMENTER"  # Создание и управление экспериментами
    APPROVER = "APPROVER"  # Ревью и одобрение экспериментов
    VIEWER = "VIEWER"  # Только чтение


class User(Base):
    """Модель пользователя системы."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole), default=UserRole.VIEWER, nullable=False, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Relationships
    created_by: Mapped["User | None"] = relationship(
        "User", remote_side="User.id", foreign_keys=[created_by_id]
    )
    approver_groups: Mapped[list["ApproverGroup"]] = relationship(
        "ApproverGroup", secondary="ApproverGroupToUser", back_populates="approvers"
    )
