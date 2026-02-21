"""API endpoints для управления группами аппруверов."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import get_current_active_admin
from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.approver_group import ApproverGroup
from app.models.user import User
from app.repositories.approver_group import ApproverGroupRepository
from app.repositories.user import UserRepository
from app.schemas.approver_group import (
    ApproverGroupCreate,
    ApproverGroupResponse,
    ApproverGroupUpdate,
)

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

    group_repo = ApproverGroupRepository(db)
    user_repo = UserRepository(db)

    # Проверка на существование группы для этого экспериментатора
    existing = await group_repo.get_by_experimenter_id(group_data.experimenter_id)
    if existing:
        raise ApiHTTPException(
            status_code=400,
            code=ErrorCode.APPROVER_GROUP_ALREADY_EXISTS,
            message=f"Группа аппруверов для экспериментатора {group_data.experimenter_id} уже существует",
        )

    users = [await user_repo.get_by_id(id) for id in group_data.approver_ids]
    if None in users or not users:
        raise ApiHTTPException(
            status_code=400,
            code=ErrorCode.USER_NOT_FOUND,
            message=f"Пользователи с ID {group_data.approver_ids} не найдены",
        )

    group = ApproverGroup(
        experimenter_id=group_data.experimenter_id,
        approvers=[],
        min_approvals_required=group_data.min_approvals_required,
    )

    created_group = await group_repo.create(group)
    return created_group


@router.get("/{experimenter_id}", response_model=ApproverGroupResponse)
async def get_approver_group(
    experimenter_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Получить группу аппруверов для экспериментатора"""
    group_repo = ApproverGroupRepository(db)
    group = await group_repo.get_by_experimenter_id(experimenter_id)

    if not group:
        raise ApiHTTPException(
            status_code=404,
            code=ErrorCode.APPROVER_GROUP_NOT_FOUND,
            message=f"Группа аппруверов для экспериментатора {experimenter_id} не найдена",
        )

    return group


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
    group_repo = ApproverGroupRepository(db)
    user_repo = UserRepository(db)
    group = await group_repo.get(group_id)

    if not group:
        raise ApiHTTPException(
            status_code=404,
            code=ErrorCode.APPROVER_GROUP_NOT_FOUND,
            message=f"Группа аппруверов с ID {group_id} не найдена",
        )

    if group_data.approver_ids is not None:
        users = [await user_repo.get_by_id(id) for id in group_data.approver_ids]
        if None in users or not users:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.USER_NOT_FOUND,
                message=f"Пользователи с ID {group_data.approver_ids} не найдены",
            )
        else:
            group.approvers = users  # type: ignore
    if group_data.min_approvals_required is not None:
        group.min_approvals_required = group_data.min_approvals_required

    updated_group = await group_repo.update(group)
    return updated_group
