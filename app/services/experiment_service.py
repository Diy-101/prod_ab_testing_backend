import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.experiment import Experiment, Variant
from app.repositories.experiment import ExperimentRepository
from app.repositories.feature_flag import FeatureFlagRepository
from app.schemas.experiment import (
    ALLOWED_TRANSITIONS,
    ExperimentCreate,
    ExperimentStatus,
    ExperimentUpdate,
)
from app.services.approval_service import ApprovalService


class ExperimentService:
    """Сервис для управления жизненным циклом экспериментов."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.experiment_repo = ExperimentRepository(db)
        self.flag_repo = FeatureFlagRepository(db)
        self.approval_service = ApprovalService(db)
