from datetime import datetime

from pydantic import BaseModel, Field

from app.models.metric import MetricType


class MetricCreate(BaseModel):
    name: str = Field(..., max_length=255)
    metric_type: MetricType
    clickhouse_query_template: str
    higher_is_bad: bool
    requires_exposure: bool = False
    use_first_exposure_only: bool = False
    event_type_filter: list[str] = Field(default_factory=list)


class MetricResponse(MetricCreate):
    id: str
    created_at: datetime


class MetricUpdate(BaseModel):
    metric_type: MetricType | None = None
    clickhouse_query_template: str | None = None
    higher_is_bad: bool | None = None
    requires_exposure: bool | None = None
    use_first_exposure_only: bool | None = None
    event_type_filter: list[str] | None = None
