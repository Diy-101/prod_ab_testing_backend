from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, Enum, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base
from app.models.experiment import experiment_version_other_metrics, experiment_version_stop_metrics

if TYPE_CHECKING:
    from app.models.experiment import ExperimentVersion


class MetricType(StrEnum):
    RATIO = "RATIO"
    PERCENTILE = "PERCENTILE"
    COUNT = "COUNT"


class Metric(Base):
    __tablename__ = "metrics"

    name: Mapped[str] = mapped_column(String(255), unique=True)
    metric_type: Mapped[str] = mapped_column(Enum(MetricType))
    clickhouse_query_template: Mapped[str] = mapped_column(Text)
    higher_is_bad: Mapped[bool] = mapped_column(Boolean)
    requires_exposure: Mapped[bool] = mapped_column(Boolean, default=False)
    use_first_exposure_only: Mapped[bool] = mapped_column(Boolean, default=False)
    event_type_filter: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)

    # Relationships
    used_as_other_in_versions: Mapped[list["ExperimentVersion"]] = relationship(
        "ExperimentVersion",
        secondary=experiment_version_other_metrics,
        back_populates="other_metrics",
    )
    used_as_stop_in_versions: Mapped[list["ExperimentVersion"]] = relationship(
        "ExperimentVersion",
        secondary=experiment_version_stop_metrics,
        back_populates="stop_metrics",
    )
