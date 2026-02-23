from datetime import datetime

from pydantic import BaseModel, Field


class Event(BaseModel):
    event_id: str
    decision_id: str | None = None
    subject_id: str | None = None
    type: str
    timestamp: datetime
    properties: dict = Field(default_factory=dict)


class EventBatch(BaseModel):
    events: list[Event]


class EventError(BaseModel):
    event_id: str
    error: str


class EventTypeBase(BaseModel):
    key: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    description: str | None = None
    required_properties: list[str] = Field(default_factory=list)
    requires_exposure: bool = False
    is_exposure: bool = False
    archived: bool = False


class EventTypeCreate(EventTypeBase):
    pass


class EventTypeUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    required_properties: list[str] | None = None
    requires_exposure: bool | None = None
    is_exposure: bool | None = None
    archived: bool | None = None


class EventTypeResponse(EventTypeBase):
    id: str

    model_config = {"from_attributes": True}
