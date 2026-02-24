from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import require_role
from app.core.runtime_metrics import get_runtime_metrics_snapshot
from app.models.user import User, UserRole
from app.schemas.metric import MetricCreate, MetricResponse, MetricUpdate
from app.services.metric_service import MetricService

router = APIRouter(prefix="/metrics", tags=["Metrics"])


def get_metric_service(db: AsyncSession = Depends(get_db)) -> MetricService:
    return MetricService(db)


@router.post("", response_model=MetricResponse, status_code=201)
async def create_metric(
    data: MetricCreate,
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: MetricService = Depends(get_metric_service),
):
    """Создать метрику.

    Требуется роль: ADMIN
    """
    return await service.create_metric(data)


@router.get("", response_model=list[MetricResponse])
async def list_metrics(
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: MetricService = Depends(get_metric_service),
):
    """Получить список метрик.

    Требуется роль: ADMIN
    """
    return await service.get_all_metrics()


@router.get("/runtime")
async def runtime_metrics(
    _: User = Depends(require_role(UserRole.VIEWER)),
):
    """Получить runtime-метрики API.

    Требуется роль: VIEWER
    """
    return get_runtime_metrics_snapshot()


@router.get("/{metric_id}", response_model=MetricResponse)
async def get_metric(
    metric_id: str,
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: MetricService = Depends(get_metric_service),
):
    """Получить метрику по ID.

    Требуется роль: ADMIN
    """
    return await service.get_metric_by_id(metric_id)


@router.put("/{metric_id}", response_model=MetricResponse)
async def update_metric(
    metric_id: str,
    data: MetricUpdate,
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: MetricService = Depends(get_metric_service),
):
    """Обновить метрику.

    Требуется роль: ADMIN
    """
    return await service.update_metric(metric_id, data)


@router.delete("/{metric_id}", status_code=204)
async def delete_metric(
    metric_id: str,
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: MetricService = Depends(get_metric_service),
):
    """Удалить метрику.

    Требуется роль: ADMIN
    """
    await service.delete_metric(metric_id)
