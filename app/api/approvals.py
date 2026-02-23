"""API endpoints для одобрения экспериментов."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import require_role
from app.models.user import User, UserRole
from app.schemas.approval import ApprovalAction, ApprovalResponse
from app.services.approval_service import ApprovalService

router = APIRouter(prefix="/approvals", tags=["Approvals"])


@router.get("/pending", response_model=list[ApprovalResponse])
async def get_pending_approvals(
    current_user: User = Depends(require_role(UserRole.APPROVER)),
    db: AsyncSession = Depends(get_db),
):
    """Получить список ожидающих одобрений для текущего аппрувера.

    Требуется роль: APPROVER
    """
    approval_service = ApprovalService(db)
    approvals = await approval_service.get_pending_approvals(current_user.id)
    return approvals


@router.post("/{experiment_id}/approve", response_model=ApprovalResponse)
async def approve_experiment(
    experiment_id: str,
    action: ApprovalAction,
    current_user: User = Depends(require_role(UserRole.APPROVER)),
    db: AsyncSession = Depends(get_db),
):
    """Одобрить эксперимент.

    Требуется роль: APPROVER
    """
    approval_service = ApprovalService(db)
    approval = await approval_service.approve_experiment(
        experiment_id, current_user.id, action.comment
    )
    return approval


@router.post("/{experiment_id}/reject", response_model=ApprovalResponse)
async def reject_experiment(
    experiment_id: str,
    action: ApprovalAction,
    current_user: User = Depends(require_role(UserRole.APPROVER)),
    db: AsyncSession = Depends(get_db),
):
    """Отклонить эксперимент.

    Требуется роль: APPROVER
    """
    approval_service = ApprovalService(db)
    approval = await approval_service.reject_experiment(
        experiment_id, current_user.id, action.comment
    )
    return approval


@router.post("/{experiment_id}/request-changes", response_model=ApprovalResponse)
async def request_changes(
    experiment_id: str,
    action: ApprovalAction,
    current_user: User = Depends(require_role(UserRole.APPROVER)),
    db: AsyncSession = Depends(get_db),
):
    """Запросить доработки по эксперименту.

    Требуется роль: APPROVER
    """
    approval_service = ApprovalService(db)
    approval = await approval_service.request_changes(
        experiment_id, current_user.id, action.comment
    )
    return approval
