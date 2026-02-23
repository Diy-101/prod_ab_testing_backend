from datetime import datetime

from fastapi import HTTPException
from pydantic import (
    BaseModel,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    field_validator,
)

from app.models.experiment import (
    Experiment,
    ExperimentResolution,
    ExperimentStatus,
    ExperimentVersion,
)
from app.utils.dsl_engine import DEFAULT_TARGETING_CONFIG, TargetingDslEngine

_targeting_engine = TargetingDslEngine(DEFAULT_TARGETING_CONFIG)


class VariantBase(BaseModel):
    name: str
    value: StrictStr | StrictInt | StrictFloat | StrictBool
    weight: int = Field(..., ge=0, le=100)
    is_control: bool = False


class VariantCreate(VariantBase):
    pass


class VariantResponse(VariantBase):
    id: str
    experiment_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class TargetingRulesDsl(BaseModel):
    dsl: str = Field(..., min_length=1)

    @field_validator("dsl")
    @classmethod
    def validate_and_normalize_dsl(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Поле dsl не должно быть пустым")
        try:
            return _targeting_engine.normalize(cleaned)
        except HTTPException as exc:
            detail = exc.detail
            if isinstance(detail, dict):
                message = str(detail.get("message", "Некорректное DSL-выражение"))
            else:
                message = "Некорректное DSL-выражение"
            raise ValueError(message) from exc


class ExperimentBase(BaseModel):
    name: str
    flag_key: str


class ExperimentCreate(ExperimentBase):
    traffic_percentage: int = Field(default=100, ge=0, le=100)
    targeting_rules: TargetingRulesDsl | None = None
    target_metrics: list[str] | None = None
    auxiliary_metrics: list[str] | None = None
    stop_metrics: list[str] | None = None
    variants: list[VariantCreate]


class ExperimentUpdate(BaseModel):
    name: str | None = None
    traffic_percentage: int | None = Field(default=None, ge=0, le=100)
    targeting_rules: TargetingRulesDsl | None = None
    target_metrics: list[str] | None = None
    auxiliary_metrics: list[str] | None = None
    stop_metrics: list[str] | None = None


class ExperimentVersionResponse(BaseModel):
    id: str
    version: int
    status: ExperimentStatus
    traffic_percentage: int
    targeting_rules: dict | None = None
    target_metric: str
    auxiliary_metrics: list[str]
    stop_metrics: list[str]
    salt: str
    created_by_id: str
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    resolution: ExperimentResolution | None = None
    winner_variant_id: str | None = None
    finish_comment: str | None = None
    variants: list[VariantResponse]

    model_config = {"from_attributes": True}

    @classmethod
    def from_version(cls, version: ExperimentVersion) -> "ExperimentVersionResponse":
        return cls(
            id=version.id,
            version=version.version,
            status=version.status,
            traffic_percentage=version.traffic_percentage,
            targeting_rules=version.targeting_rules,
            target_metric=(
                version.target_metric.name if version.target_metric else version.target_metric_id
            ),
            auxiliary_metrics=[metric.name for metric in version.other_metrics],
            stop_metrics=[metric.name for metric in version.stop_metrics],
            salt=version.salt,
            created_by_id=version.created_by_id,
            created_at=version.created_at,
            started_at=version.started_at,
            finished_at=version.finished_at,
            resolution=version.resolution,
            winner_variant_id=version.winner_variant_id,
            finish_comment=version.finish_comment,
            variants=[
                VariantResponse(
                    id=v.id,
                    experiment_id=version.experiment_id,
                    name=v.name,
                    value=v.value,
                    weight=v.weight,
                    is_control=v.is_control,
                    created_at=v.created_at,
                )
                for v in version.variants
            ],
        )


class ExperimentResponse(ExperimentBase):
    id: str
    description: str | None = None
    created_at: datetime
    updated_at: datetime
    created_by_id: str
    approval_count: int
    current_version: ExperimentVersionResponse

    model_config = {"from_attributes": True}


class ExperimentFinish(BaseModel):
    resolution: ExperimentResolution
    winner_variant_id: str | None = None
    finish_comment: str


def build_experiment_response(experiment: Experiment) -> ExperimentResponse:
    if not experiment.current_version:
        raise ValueError("Experiment has no current_version")
    return ExperimentResponse(
        id=experiment.id,
        name=experiment.name,
        description=experiment.description,
        flag_key=experiment.flag_key,
        created_at=experiment.created_at,
        updated_at=experiment.updated_at,
        created_by_id=experiment.created_by_id,
        approval_count=getattr(experiment, "_approval_count", 0),
        current_version=ExperimentVersionResponse.from_version(experiment.current_version),
    )
