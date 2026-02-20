from datetime import datetime

from pydantic import BaseModel, Field

from app.models.experiment import ExperimentStatus


class VariantBase(BaseModel):
    name: str
    value: str
    weight: int = Field(..., ge=0, le=100)


class VariantCreate(VariantBase):
    pass


class VariantResponse(VariantBase):
    id: str
    experiment_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ExperimentBase(BaseModel):
    name: str
    flag_key: str
    traffic_percentage: int = Field(default=100, ge=0, le=100)
    targeting_rules: dict | None = None


class ExperimentCreate(ExperimentBase):
    variants: list[VariantCreate]


class ExperimentUpdate(BaseModel):
    name: str | None = None
    traffic_percentage: int | None = Field(default=None, ge=0, le=100)
    targeting_rules: dict | None = None


class ExperimentResponse(ExperimentBase):
    id: str
    status: ExperimentStatus
    salt: str
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    variants: list[VariantResponse]
    created_by_id: str
    approval_count: int
    
    model_config = {"from_attributes": True}
