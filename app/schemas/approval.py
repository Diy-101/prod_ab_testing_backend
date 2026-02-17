from datetime import datetime

from pydantic import BaseModel, Field

from app.models.approval import ApprovalStatus


class ApprovalBase(BaseModel):
    comment: str | None = None


class ApprovalCreate(ApprovalBase):
    experiment_id: str
    approver_id: str


class ApprovalUpdate(BaseModel):
    status: ApprovalStatus
    comment: str | None = None


class ApprovalResponse(ApprovalBase):
    id: str
    experiment_id: str
    approver_id: str
    status: ApprovalStatus
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ApprovalAction(BaseModel):
    """Схема для одобрения/отклонения эксперимента."""

    comment: str | None = Field(None, max_length=1000)
