from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import require_role
from app.models.user import User, UserRole
from app.schemas.experiment import (
    ExperimentCreate,
    ExperimentFinish,
    ExperimentResponse,
    ExperimentUpdate,
)
from app.services.experiment_service import ExperimentService

router = APIRouter(prefix="/experiments", tags=["Experiments"])


@router.post("", response_model=ExperimentResponse, status_code=201)
async def create_experiment(
    data: ExperimentCreate,
    user: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> ExperimentResponse:
    """Создать новый эксперимент.

    Требуется роль: EXPERIMENTER
    """
    service = ExperimentService(db)
    experiment = await service.create_experiment(data, user.id)
    return ExperimentResponse.model_validate(experiment)


@router.get("", response_model=list[ExperimentResponse])
async def list_experiments(
    flag_key: str | None = Query(None, description="Фильтр по ключу фича-флага"),
    _: User = Depends(require_role(UserRole.VIEWER)),
    db: AsyncSession = Depends(get_db),
) -> list[ExperimentResponse]:
    """Получить список экспериментов.

    Требуется роль: VIEWER
    """
    service = ExperimentService(db)
    experiments = await service.list_experiments(flag_key=flag_key)
    return [ExperimentResponse.model_validate(exp) for exp in experiments]


@router.get("/{experiment_id}", response_model=ExperimentResponse)
async def get_experiment(
    experiment_id: str,
    _: User = Depends(require_role(UserRole.VIEWER)),
    db: AsyncSession = Depends(get_db),
) -> ExperimentResponse:
    """Получить эксперимент по ID.

    Требуется роль: VIEWER
    """
    service = ExperimentService(db)
    experiment = await service.get_experiment(experiment_id)
    return ExperimentResponse.model_validate(experiment)


@router.put("/{experiment_id}", response_model=ExperimentResponse)
async def update_experiment(
    experiment_id: str,
    data: ExperimentUpdate,
    user: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> ExperimentResponse:
    """Обновить эксперимент (допустимо только в DRAFT).

    Требуется роль: EXPERIMENTER
    """
    service = ExperimentService(db)
    experiment = await service.update_experiment(experiment_id, user.id, data)
    return ExperimentResponse.model_validate(experiment)


@router.post("/{experiment_id}/submit", status_code=204)
async def submit_experiment(
    experiment_id: str,
    user: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Отправить эксперимент на ревью (DRAFT -> PENDING_APPROVAL).

    Требуется роль: EXPERIMENTER
    """
    service = ExperimentService(db)
    await service.submit_for_review(experiment_id, user.id)


@router.post("/{experiment_id}/launch", status_code=204)
async def launch_experiment(
    experiment_id: str,
    user: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Запустить эксперимент (APPROVED -> ACTIVE).

    Требуется роль: EXPERIMENTER
    """
    service = ExperimentService(db)
    await service.launch_experiment(experiment_id, user.id)


@router.post("/{experiment_id}/pause", status_code=204)
async def pause_experiment(
    experiment_id: str,
    user: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Приостановить эксперимент (ACTIVE -> PAUSED).

    Требуется роль: EXPERIMENTER
    """
    service = ExperimentService(db)
    await service.pause_experiment(experiment_id, user.id)


@router.post("/{experiment_id}/resume", status_code=204)
async def resume_experiment(
    experiment_id: str,
    user: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Возобновить эксперимент (PAUSED -> ACTIVE).

    Требуется роль: EXPERIMENTER
    """
    service = ExperimentService(db)
    await service.resume_experiment(experiment_id, user.id)


@router.post("/{experiment_id}/finish", status_code=204)
async def finish_experiment(
    experiment_id: str,
    finish_data: ExperimentFinish,
    user: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Завершить эксперимент (ACTIVE/PAUSED -> FINISHED).

    Требуется роль: EXPERIMENTER
    """
    service = ExperimentService(db)
    await service.finish_experiment(experiment_id, user.id, finish_data)


@router.post("/{experiment_id}/archive", status_code=204)
async def archive_experiment(
    experiment_id: str,
    user: User = Depends(require_role(UserRole.EXPERIMENTER)),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Архивировать эксперимент (FINISHED/REJECTED -> ARCHIVED).

    Требуется роль: EXPERIMENTER
    """
    service = ExperimentService(db)
    await service.archive_experiment(experiment_id, user.id)
