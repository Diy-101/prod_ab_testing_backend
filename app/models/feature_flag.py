from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, Enum, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base


class FlagValueType(StrEnum):
    STRING = "string"
    NUMBER = "number"
    BOOL = "bool"


class FeatureFlag(Base):
    __tablename__ = "feature_flags"

    key: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    value_type: Mapped[FlagValueType] = mapped_column(
        Enum(FlagValueType), default=FlagValueType.STRING, nullable=False
    )
    default_value: Mapped[str | int | float | bool] = mapped_column(JSON, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
