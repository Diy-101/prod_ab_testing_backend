from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.notification_channel import NotificationChannelType
from app.models.notification_dispatch import NotificationDispatchStatus
from app.models.notification_event import NotificationEventType, NotificationSeverity
from app.models.notification_rule import NotificationSourceType


def is_valid_telegram_chat_id(value: str) -> bool:
    raw = value.strip()
    if not raw:
        return False
    try:
        int(raw)
    except (TypeError, ValueError):
        return False
    return True


class NotificationChannelBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    channel_type: NotificationChannelType
    destination: str = Field(..., min_length=1, max_length=512)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_destination(self) -> "NotificationChannelBase":
        if self.channel_type == NotificationChannelType.TELEGRAM and not is_valid_telegram_chat_id(
            self.destination
        ):
            raise ValueError(
                "Для TELEGRAM канала destination должен быть chat_id (целое число, например -1001234567890)"
            )
        return self


class NotificationChannelCreate(NotificationChannelBase):
    pass


class NotificationChannelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    destination: str | None = Field(default=None, min_length=1, max_length=512)
    is_active: bool | None = None


class NotificationChannelResponse(NotificationChannelBase):
    id: str
    created_by_id: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationRuleBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    is_active: bool = True
    source_type: NotificationSourceType = NotificationSourceType.ALL
    source_value: str | None = None
    event_types: list[NotificationEventType] = Field(default_factory=list)
    severities: list[NotificationSeverity] = Field(default_factory=list)
    metric_names: list[str] = Field(default_factory=list)
    environments: list[str] = Field(default_factory=list)
    active_from_hour_utc: int | None = Field(default=None, ge=0, le=23)
    active_to_hour_utc: int | None = Field(default=None, ge=0, le=23)
    dedup_window_seconds: int = Field(default=600, ge=0)
    rate_limit_count: int = Field(default=3, ge=0)
    rate_limit_window_seconds: int = Field(default=900, ge=1)
    grouping_enabled: bool = True
    message_template: str | None = None

    @field_validator("source_value")
    @classmethod
    def validate_source_value(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class NotificationRuleCreate(NotificationRuleBase):
    channel_ids: list[str] = Field(default_factory=list, min_length=1)


class NotificationRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    is_active: bool | None = None
    source_type: NotificationSourceType | None = None
    source_value: str | None = None
    event_types: list[NotificationEventType] | None = None
    severities: list[NotificationSeverity] | None = None
    metric_names: list[str] | None = None
    environments: list[str] | None = None
    active_from_hour_utc: int | None = Field(default=None, ge=0, le=23)
    active_to_hour_utc: int | None = Field(default=None, ge=0, le=23)
    dedup_window_seconds: int | None = Field(default=None, ge=0)
    rate_limit_count: int | None = Field(default=None, ge=0)
    rate_limit_window_seconds: int | None = Field(default=None, ge=1)
    grouping_enabled: bool | None = None
    message_template: str | None = None
    channel_ids: list[str] | None = None


class NotificationRuleResponse(NotificationRuleBase):
    id: str
    created_by_id: str
    channel_ids: list[str]
    created_at: datetime
    updated_at: datetime


class NotificationHistoryItem(BaseModel):
    id: str
    event_id: str | None
    rule_id: str
    channel_id: str
    status: NotificationDispatchStatus
    attempt_count: int
    provider_message_id: str | None
    error: str | None
    message: str
    dedup_key: str | None
    created_at: datetime
    sent_at: datetime | None
    event_type: NotificationEventType | None
    severity: NotificationSeverity | None
    experiment_id: str | None


class NotificationHistoryResponse(BaseModel):
    items: list[NotificationHistoryItem]
