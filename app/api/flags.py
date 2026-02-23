# app.api.flags.py

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import require_role
from app.models.user import User, UserRole
from app.schemas.feature_flag import (
    FeatureFlagCreate,
    FeatureFlagResponse,
    FeatureFlagUpdate,
)
from app.services.flags_service import FeatureFlagService

router = APIRouter(prefix="/flags", tags=["Feature Flags"])


@router.get("", response_model=list[FeatureFlagResponse])
async def list_flags(
    _: User = Depends(require_role(UserRole.VIEWER)),
    db: AsyncSession = Depends(get_db),
) -> list[FeatureFlagResponse]:
    """Получить список всех feature flags.

    Требуется роль: VIEWER
    """
    service = FeatureFlagService(db)
    flags = await service.list_flags()
    return [FeatureFlagResponse.model_validate(flag) for flag in flags]


@router.post("", response_model=FeatureFlagResponse, status_code=201)
async def create_flag(
    flag_data: FeatureFlagCreate,
    _: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> FeatureFlagResponse:
    """Создать новый feature flag.

    Требуется роль: EXPERIMENTER
    """
    service = FeatureFlagService(db)
    flag = await service.create_flag(flag_data)
    return FeatureFlagResponse.model_validate(flag)


@router.get("/{flag_id}", response_model=FeatureFlagResponse)
async def get_flag(
    flag_id: str,
    _: User = Depends(require_role(UserRole.VIEWER)),
    db: AsyncSession = Depends(get_db),
) -> FeatureFlagResponse:
    """Получить feature flag по ID.

    Требуется роль: VIEWER
    """
    service = FeatureFlagService(db)
    flag = await service.get_flag(flag_id)
    return FeatureFlagResponse.model_validate(flag)


@router.patch("/{flag_id}", response_model=FeatureFlagResponse)
async def update_flag(
    flag_id: str,
    flag_data: FeatureFlagUpdate,
    _: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> FeatureFlagResponse:
    """Обновить значение по умолчанию feature flag.

    Требуется роль: EXPERIMENTER
    """
    service = FeatureFlagService(db)
    flag = await service.update_flag(flag_id, flag_data)
    return FeatureFlagResponse.model_validate(flag)


@router.delete("/{flag_id}", status_code=204)
async def delete_flag(
    flag_id: str,
    _: User = Depends(require_role(UserRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Удалить feature flag.

    Требуется роль: ADMIN
    """
    service = FeatureFlagService(db)
    await service.delete_flag(flag_id)
