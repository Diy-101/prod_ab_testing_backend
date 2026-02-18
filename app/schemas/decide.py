from datetime import datetime

from pydantic import BaseModel


class Decision(BaseModel):
    id: str
    user_id: str
    flag_key: str
    experiment_id: str | None = None
    variant_id: str | None = None
    value: str
    is_default: bool
    created_at: datetime
