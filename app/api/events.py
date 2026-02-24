from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import require_role
from app.core.runtime_metrics import inc_runtime_metric
from app.models.user import User, UserRole
from app.schemas.event import EventBatch, EventTypeCreate, EventTypeResponse, EventTypeUpdate
from app.services.event_service import EventService

router = APIRouter(prefix="/events", tags=["Events"])


def get_event_service(db: AsyncSession = Depends(get_db)) -> EventService:
    return EventService(db)


@router.post("/batch")
async def process_events(
    batch: EventBatch,
    event_service: EventService = Depends(get_event_service),
):
    """Принять батч событий от продукта.

    Требуется роль: не требуется
    """
    result = await event_service.process_batch(batch)
    inc_runtime_metric("events_batches_total", 1)
    inc_runtime_metric("events_accepted_total", int(result.get("accepted", 0)))
    return result


@router.post("/types", response_model=EventTypeResponse, status_code=201)
async def create_event_type(
    data: EventTypeCreate,
    _: User = Depends(require_role(UserRole.ADMIN)),
    event_service: EventService = Depends(get_event_service),
):
    """Создать тип события в каталоге.

    Требуется роль: ADMIN
    """
    return await event_service.create_event_type(data)


@router.get("/types", response_model=list[EventTypeResponse])
async def list_event_types(
    _: User = Depends(require_role(UserRole.ADMIN)),
    event_service: EventService = Depends(get_event_service),
):
    """Получить список типов событий.

    Требуется роль: ADMIN
    """
    return await event_service.list_event_types()


@router.get("/types/{key}", response_model=EventTypeResponse)
async def get_event_type(
    key: str,
    _: User = Depends(require_role(UserRole.ADMIN)),
    event_service: EventService = Depends(get_event_service),
):
    """Получить тип события по ключу.

    Требуется роль: ADMIN
    """
    return await event_service.get_event_type(key)


@router.put("/types/{key}", response_model=EventTypeResponse)
async def update_event_type(
    key: str,
    data: EventTypeUpdate,
    _: User = Depends(require_role(UserRole.ADMIN)),
    event_service: EventService = Depends(get_event_service),
):
    """Обновить тип события.

    Требуется роль: ADMIN
    """
    return await event_service.update_event_type(key, data)


@router.post("/types/{key}/archive", response_model=EventTypeResponse)
async def archive_event_type(
    key: str,
    _: User = Depends(require_role(UserRole.ADMIN)),
    event_service: EventService = Depends(get_event_service),
):
    """Архивировать тип события.

    Требуется роль: ADMIN
    """
    return await event_service.archive_event_type(key)
