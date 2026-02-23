from datetime import datetime

from pydantic import (
    BaseModel,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    model_validator,
)

from app.models.feature_flag import FlagValueType

FlagValue = StrictStr | StrictInt | StrictFloat | StrictBool


class FeatureFlagBase(BaseModel):
    key: str = Field(..., pattern=r"^[a-z0-9_]+$")
    value_type: FlagValueType
    default_value: FlagValue
    description: str | None = None

    @model_validator(mode="after")
    def validate_value_type(self) -> "FeatureFlagBase":
        # Проверяем соответствие default_value типу флага
        if self.value_type == FlagValueType.STRING and not isinstance(self.default_value, str):
            raise ValueError("default_value должен быть строкой")
        if self.value_type == FlagValueType.BOOL and not isinstance(self.default_value, bool):
            raise ValueError("default_value должен быть bool")
        if self.value_type == FlagValueType.NUMBER and (
            not isinstance(self.default_value, (int, float)) or isinstance(self.default_value, bool)
        ):
            raise ValueError("default_value должен быть числом")
        return self


class FeatureFlagCreate(FeatureFlagBase):
    pass


class FeatureFlagUpdate(BaseModel):
    default_value: FlagValue | None = None


class FeatureFlagResponse(FeatureFlagBase):
    id: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
