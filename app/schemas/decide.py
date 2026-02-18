from pydantic import BaseModel

from app.core.exceptions import FlagError


class DecideRequest(BaseModel):
    subject_id: str
    context: dict = {}
    flags: list[str]


class FlagDecision(BaseModel):
    value: str
    decision_id: str
    experiment_id: str | None = None
    variant_id: str | None = None


class DecideResponse(BaseModel):
    decisions: dict[str, FlagDecision]
    errors: dict[str, FlagError] = {}
