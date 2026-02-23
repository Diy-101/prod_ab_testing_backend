"""API endpoints для управления группами аппруверов."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import get_current_active_admin, require_role
from app.models.user import User, UserRole
from app.schemas.approver_group import (
    ApproverGroupCreate,
    ApproverGroupResponse,
    ApproverGroupUpdate,
)
from app.services.approver_group_service import ApproverGroupService

router = APIRouter(prefix="/approver-groups", tags=["Approver Groups"])


@router.post("", response_model=ApproverGroupResponse)
async def create_approver_group(
    group_data: ApproverGroupCreate,
    _: User = Depends(get_current_active_admin),
    db: AsyncSession = Depends(get_db),
):
    """Создать группу аппруверов

    Требуется роль: ADMIN
    """
    approver_group_service = ApproverGroupService(db)
    created_group = await approver_group_service.create_approver_group(group_data)
    return created_group


@router.get("/{experimenter_id}", response_model=ApproverGroupResponse)
async def get_approver_group(
    experimenter_id: str,
    _: User = Depends(require_role(UserRole.VIEWER)),
    db: AsyncSession = Depends(get_db),
):
    """Получить группу аппруверов для экспериментатора

    Требуется роль: VIEWER
    """
    approver_group_service = ApproverGroupService(db)
    approver_group = await approver_group_service.get_approver_group_for_experimenter(
        experimenter_id
    )
    return approver_group


@router.patch("/{group_id}", response_model=ApproverGroupResponse)
async def update_approver_group(
    group_id: str,
    group_data: ApproverGroupUpdate,
    _: User = Depends(get_current_active_admin),
    db: AsyncSession = Depends(get_db),
):
    """Обновить группу аппруверов

    Требуется роль: ADMIN
    """
    approver_group_service = ApproverGroupService(db)
    updated_group = await approver_group_service.update_approver_group(group_id, group_data)
    return updated_group
