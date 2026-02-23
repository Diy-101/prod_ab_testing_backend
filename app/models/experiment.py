from datetime import UTC, datetime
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
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models.metric import Metric

experiment_version_other_metrics = Table(
    "experiment_version_other_metrics",
    Base.metadata,
    Column(
        "experiment_version_id",
        String(36),
        ForeignKey("experiment_versions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "metric_id",
        String(36),
        ForeignKey("metrics.id", ondelete="RESTRICT"),  # нельзя удалить метрику если используется
        primary_key=True,
    ),
)

experiment_version_stop_metrics = Table(
    "experiment_version_stop_metrics",
    Base.metadata,
    Column(
        "experiment_version_id",
        String(36),
        ForeignKey("experiment_versions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "metric_id",
        String(36),
        ForeignKey("metrics.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
)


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


class ExperimentVersion(Base):
    __tablename__ = "experiment_versions"
    __table_args__ = (UniqueConstraint("experiment_id", "version", name="uq_experiment_version"),)

    experiment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("experiments.id", ondelete="CASCADE"), nullable=False, index=True
    )

    version: Mapped[int] = mapped_column(Integer, nullable=False)

    status: Mapped[ExperimentStatus] = mapped_column(
        Enum(ExperimentStatus), default=ExperimentStatus.DRAFT, nullable=False, index=True
    )

    traffic_percentage: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    targeting_rules: Mapped[dict | None] = mapped_column(
        JSON, nullable=True
    )  # Всегда храним как {"dsl": "user.country == 'RU' AND app.version >= '1.6.0'"}

    target_metric_id: Mapped[str] = mapped_column(ForeignKey("metrics.id"), nullable=False)

    salt: Mapped[str] = mapped_column(String(64), nullable=False)

    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution: Mapped[ExperimentResolution | None] = mapped_column(
        Enum(ExperimentResolution), nullable=True
    )
    winner_variant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("variants.id"), nullable=True
    )
    finish_comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    experiment: Mapped["Experiment"] = relationship(
        "Experiment",
        back_populates="versions",
        foreign_keys=[experiment_id],
    )
    variants: Mapped[list["Variant"]] = relationship(
        "Variant",
        back_populates="experiment_version",
        cascade="all, delete-orphan",
        foreign_keys="Variant.experiment_version_id",
    )
    experiment_history: Mapped[list["ExperimentHistory"]] = relationship(
        "ExperimentHistory",
        back_populates="experiment_version",
        cascade="all, delete-orphan",
        foreign_keys="ExperimentHistory.experiment_version_id",
    )
    target_metric: Mapped["Metric"] = relationship(
        "Metric",
        foreign_keys=[target_metric_id],
    )
    other_metrics: Mapped[list["Metric"]] = relationship(
        "Metric",
        secondary=experiment_version_other_metrics,
        back_populates="used_as_other_in_versions",
    )
    stop_metrics: Mapped[list["Metric"]] = relationship(
        "Metric",
        secondary=experiment_version_stop_metrics,
        back_populates="used_as_stop_in_versions",
    )


class Experiment(Base):
    __tablename__ = "experiments"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(nullable=True)

    flag_key: Mapped[str] = mapped_column(
        String(255), ForeignKey("feature_flags.key"), nullable=False, index=True
    )

    # какая версия сейчас "активна"
    current_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("experiment_versions.id"),
        nullable=True,
    )

    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    # Relationships
    current_version: Mapped["ExperimentVersion"] = relationship(
        "ExperimentVersion",
        foreign_keys=[current_version_id],
        lazy="joined",
        post_update=True,
    )

    versions: Mapped[list["ExperimentVersion"]] = relationship(
        "ExperimentVersion",
        back_populates="experiment",
        cascade="all, delete-orphan",
        foreign_keys="ExperimentVersion.experiment_id",
    )

    history: Mapped[list["ExperimentHistory"]] = relationship(
        "ExperimentHistory",
        back_populates="experiment",
        cascade="all, delete-orphan",
        foreign_keys="ExperimentHistory.experiment_id",
    )

    @property
    def status(self) -> ExperimentStatus:
        if self.current_version:
            return self.current_version.status
        return ExperimentStatus.DRAFT

    @property
    def version(self) -> int:
        return self.current_version.version if self.current_version else 0

    @property
    def traffic_percentage(self) -> int | None:
        return self.current_version.traffic_percentage if self.current_version else None

    @property
    def targeting_rules(self) -> dict | None:
        return self.current_version.targeting_rules if self.current_version else None

    @property
    def target_metrics(self) -> list[str] | None:
        if not self.current_version:
            return None
        return [self.current_version.target_metric_id]

    @property
    def auxiliary_metrics(self) -> list[str] | None:
        if not self.current_version:
            return None
        return [metric.id for metric in self.current_version.other_metrics]

    @property
    def salt(self) -> str | None:
        return self.current_version.salt if self.current_version else None

    @property
    def started_at(self) -> datetime | None:
        return self.current_version.started_at if self.current_version else None

    @property
    def finished_at(self) -> datetime | None:
        return self.current_version.finished_at if self.current_version else None

    @property
    def resolution(self) -> ExperimentResolution | None:
        return self.current_version.resolution if self.current_version else None

    @property
    def variants(self) -> list["Variant"]:
        return self.current_version.variants if self.current_version else []

    @property
    def winner_variant_id(self) -> str | None:
        return None

    @property
    def finish_comment(self) -> str | None:
        return None

    @property
    def approval_count(self) -> int:
        return getattr(self, "_approval_count", 0)

    @approval_count.setter
    def approval_count(self, value: int) -> None:
        self._approval_count = value


class ExperimentHistory(Base):
    __tablename__ = "experiment_history"

    experiment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("experiments.id"), nullable=False, index=True
    )
    experiment_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("experiment_versions.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)

    # Relationships
    experiment: Mapped["Experiment"] = relationship(
        "Experiment", back_populates="history", foreign_keys=[experiment_id]
    )
    experiment_version: Mapped["ExperimentVersion"] = relationship(
        "ExperimentVersion",
        back_populates="experiment_history",
        foreign_keys=[experiment_version_id],
    )


class Variant(Base):
    __tablename__ = "variants"

    experiment_version_id: Mapped[str] = mapped_column(
        String(255), ForeignKey("experiment_versions.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    value: Mapped[str | int | float | bool] = mapped_column(JSON, nullable=False)
    weight: Mapped[int] = mapped_column(Integer, nullable=False)
    is_control: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)

    # Relationships
    experiment_version: Mapped["ExperimentVersion"] = relationship(
        "ExperimentVersion", back_populates="variants", foreign_keys=[experiment_version_id]
    )

    @property
    def experiment_id(self) -> str | None:
        if not self.experiment_version:
            return None
        return self.experiment_version.experiment_id
