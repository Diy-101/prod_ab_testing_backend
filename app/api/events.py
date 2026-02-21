from fastapi import APIRouter, Depends

from app.schemas.event import EventBatch
from app.services.event_service import EventService

router = APIRouter(prefix="/events", tags=["Events"])


@router.post("/batch")
async def process_events(
    batch: EventBatch,
    event_service: EventService = Depends(EventService),
):
    return await event_service.process_batch(batch)
