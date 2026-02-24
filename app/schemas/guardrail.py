from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.guardrail import GuardrailAction


class GuardrailBase(BaseModel):
    experiment_id: str
    metric_name: str
    threshold: float
    window_minutes: int
    action: GuardrailAction = GuardrailAction.PAUSE
    is_active: bool = True


class GuardrailCreate(GuardrailBase):
    pass


class GuardrailUpdate(BaseModel):
    metric_name: str | None = None
    threshold: float | None = None
    window_minutes: int | None = None
    action: GuardrailAction | None = None
    is_active: bool | None = None


class GuardrailResponse(GuardrailBase):
    id: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class GuardrailTriggerResponse(BaseModel):
    id: str
    guardrail_id: str
    experiment_id: str
    metric_id: str
    threshold: float
    window_minutes: int
    actual_value: float
    action: GuardrailAction
    triggered_at: datetime

    model_config = ConfigDict(from_attributes=True)
