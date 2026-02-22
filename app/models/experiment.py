from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class ExperimentStatus(StrEnum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    FINISHED = "FINISHED"
    REJECTED = "REJECTED"
    ARCHIVED = "ARCHIVED"


class ExperimentResolution(StrEnum):
    ROLLOUT_WINNER = "ROLLOUT_WINNER"
    ROLLBACK = "ROLLBACK"
    NO_EFFECT = "NO_EFFECT"


class Experiment(Base):
    __tablename__ = "experiments"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    flag_key: Mapped[str] = mapped_column(
        String(255), ForeignKey("feature_flags.key"), nullable=False, index=True
    )
    status: Mapped[ExperimentStatus] = mapped_column(
        Enum(ExperimentStatus), default=ExperimentStatus.DRAFT, nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    traffic_percentage: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    targeting_rules: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    target_metrics: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    auxiliary_metrics: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    salt: Mapped[str] = mapped_column(String(64), nullable=False)

    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )
    approval_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    resolution: Mapped[ExperimentResolution | None] = mapped_column(
        Enum(ExperimentResolution), nullable=True
    )
    winner_variant_id: Mapped[str | None] = mapped_column(
        String(255), ForeignKey("variants.id", ondelete="SET NULL"), nullable=True
    )
    finish_comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    variants: Mapped[list["Variant"]] = relationship(
        "Variant", back_populates="experiment", cascade="all, delete-orphan"
    )
    created_by: Mapped["User"] = relationship("User", foreign_keys=[created_by_id])


class Variant(Base):
    __tablename__ = "variants"

    experiment_id: Mapped[str] = mapped_column(
        String(255), ForeignKey("experiments.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    weight: Mapped[int] = mapped_column(Integer, nullable=False)
    is_control: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)

    # Relationships
    experiment: Mapped["Experiment"] = relationship(
        "Experiment", back_populates="variants", foreign_keys=[experiment_id]
    )


class ExperimentHistory(Base):
    __tablename__ = "experiment_history"

    experiment_id: Mapped[str] = mapped_column(
        String(255), ForeignKey("experiments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    config: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)

    experiment: Mapped["Experiment"] = relationship("Experiment", foreign_keys=[experiment_id])
