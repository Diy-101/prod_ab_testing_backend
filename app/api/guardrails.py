from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import require_role
from app.models.user import User, UserRole
from app.schemas.guardrail import GuardrailCreate, GuardrailResponse, GuardrailTriggerResponse
from app.services.guardrail_service import GuardrailService

router = APIRouter(prefix="/guardrails", tags=["Guardrails"])


def get_guardrail_service(db: AsyncSession = Depends(get_db)) -> GuardrailService:
    return GuardrailService(db)


@router.post("/", response_model=GuardrailResponse, status_code=status.HTTP_201_CREATED)
async def create_guardrail(
    data: GuardrailCreate,
    guardrail_service: GuardrailService = Depends(get_guardrail_service),
    current_user: User = Depends(require_role(UserRole.ADMIN)),
):
    """Создать guardrail.

    Требуется роль: ADMIN
    """
    return await guardrail_service.create_guardrail(data, user_id=current_user.id)


@router.get("/experiment/{experiment_id}", response_model=list[GuardrailResponse])
async def get_guardrails_for_experiment(
    experiment_id: str,
    guardrail_service: GuardrailService = Depends(get_guardrail_service),
    _: User = Depends(require_role(UserRole.VIEWER)),
):
    """Получить guardrails эксперимента.

    Требуется роль: VIEWER
    """
    return await guardrail_service.get_by_experiment(experiment_id)


@router.get("/triggers/experiment/{experiment_id}", response_model=list[GuardrailTriggerResponse])
async def get_guardrail_triggers_for_experiment(
    experiment_id: str,
    guardrail_service: GuardrailService = Depends(get_guardrail_service),
    _: User = Depends(require_role(UserRole.VIEWER)),
):
    """Получить историю срабатываний guardrail для эксперимента.

    Требуется роль: VIEWER
    """
    return await guardrail_service.get_triggers_by_experiment(experiment_id)


@router.post("/check-now", status_code=status.HTTP_200_OK)
async def check_guardrails_now(
    guardrail_service: GuardrailService = Depends(get_guardrail_service),
    _: User = Depends(require_role(UserRole.ADMIN)),
):
    """Принудительно запустить проверку guardrail.

    Требуется роль: ADMIN
    """
    await guardrail_service.check_now()
    return {"status": "ok"}


@router.delete("/{guardrail_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_guardrail(
    guardrail_id: str,
    guardrail_service: GuardrailService = Depends(get_guardrail_service),
    current_user: User = Depends(require_role(UserRole.ADMIN)),
):
    """Удалить guardrail.

    Требуется роль: ADMIN
    """
    await guardrail_service.delete_guardrail(guardrail_id, user_id=current_user.id)
