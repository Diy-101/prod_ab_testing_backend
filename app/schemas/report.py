from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models.metric import MetricType


class VariantStats(BaseModel):
    variant_id: str
    exposures: int
    conversions: int
    conversion_rate: float


class MetricVariantValue(BaseModel):
    variant_id: str
    users: float
    events: float


class MetricSeriesPoint(BaseModel):
    week_start: datetime
    variant_id: str
    users: float
    events: float


class MetricAttribution(BaseModel):
    requires_exposure: bool
    use_first_exposure_only: bool
    event_type_filter: list[str]


class MetricResult(BaseModel):
    metric_name: str
    metric_type: MetricType
    higher_is_bad: bool
    attribution: MetricAttribution
    variant_values: list[MetricVariantValue]
    series: list[MetricSeriesPoint] = []


class ReportContext(BaseModel):
    window_start: datetime | None
    window_end: datetime | None
    aggregation_unit: str


class ExperimentReport(BaseModel):
    experiment_id: str
    report_date: datetime
    context: ReportContext
    total_exposures: int
    total_conversions: int
    variant_stats: list[VariantStats]
    metrics: list[MetricResult] = []

    model_config = ConfigDict(from_attributes=True)


class GenerateReportRequest(BaseModel):
    experiment_id: str
    conversion_event_type: str = "conversion"
    start_date: datetime | None = None
    end_date: datetime | None = None


class FinalizeExperimentRequest(BaseModel):
    resolution: Literal["rollout", "rollback", "no_effect"]
    reason: str
