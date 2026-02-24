"""API endpoint для runtime decision."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.runtime_metrics import inc_runtime_metric
from app.schemas.decide import DecideRequest, DecideResponse
from app.services.decision_service import DecisionService

router = APIRouter(prefix="/decide", tags=["Decide"])


@router.post("", response_model=DecideResponse)
async def decide(request: DecideRequest, db: AsyncSession = Depends(get_db)) -> JSONResponse:
    """Принять решение по событию.

    Требуется роль: не требуется
    """
    service = DecisionService(db)
    response, status_code = await service.decide(request)
    inc_runtime_metric("decisions_total", len(response.decisions))
    return JSONResponse(status_code=status_code, content=response.model_dump())
