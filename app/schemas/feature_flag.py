from datetime import datetime

from pydantic import BaseModel, Field


class FeatureFlagBase(BaseModel):
    key: str = Field(..., pattern=r"^[a-z0-9_]+$")
    default_value: str
    description: str | None = None


class FeatureFlagCreate(FeatureFlagBase):
    pass


class FeatureFlagUpdate(BaseModel):
    default_value: str | None = None
    description: str | None = None


class FeatureFlagResponse(FeatureFlagBase):
    id: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
