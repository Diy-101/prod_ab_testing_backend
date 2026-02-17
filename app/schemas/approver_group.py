from datetime import datetime

from pydantic import BaseModel, Field


class ApproverGroupBase(BaseModel):
    approver_ids: list[str] = Field(default_factory=list)
    min_approvals_required: int = Field(default=1, ge=1)


class ApproverGroupCreate(ApproverGroupBase):
    experimenter_id: str


class ApproverGroupUpdate(BaseModel):
    approver_ids: list[str] | None = None
    min_approvals_required: int | None = Field(None, ge=1)


class ApproverGroupResponse(ApproverGroupBase):
    id: str
    experimenter_id: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
