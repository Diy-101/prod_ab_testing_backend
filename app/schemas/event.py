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
