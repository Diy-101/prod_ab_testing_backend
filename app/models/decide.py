from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base

if TYPE_CHECKING:
    from app.models.experiment import Experiment, Variant
    from app.models.feature_flag import FeatureFlag


class Decision(Base):
    __tablename__ = "decisions"

    subject_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    flag_key: Mapped[str] = mapped_column(
        ForeignKey("feature_flags.key"), nullable=False, index=True
    )
    experiment_id: Mapped[str | None] = mapped_column(ForeignKey("experiments.id"), nullable=True)
    variant_id: Mapped[str | None] = mapped_column(ForeignKey("variants.id"), nullable=True)
    value: Mapped[str | int | float | bool] = mapped_column(JSON, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    context: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    flag: Mapped["FeatureFlag"] = relationship("FeatureFlag", foreign_keys=[flag_key])
    experiment: Mapped["Experiment | None"] = relationship(
        "Experiment", foreign_keys=[experiment_id]
    )
    variant: Mapped["Variant | None"] = relationship("Variant", foreign_keys=[variant_id])
