from fastapi import APIRouter, Depends, HTTPException

from app.schemas.event import EventBatch
from app.services.event_service import EventService

router = APIRouter(prefix="/events", tags=["Events"])


@router.post("/batch")
async def process_events(
    batch: EventBatch,
    event_service: EventService = Depends(EventService),
):
    try:
        return await event_service.process_batch(batch)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
