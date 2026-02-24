from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import require_role
from app.core.runtime_metrics import inc_runtime_metric
from app.models.user import User, UserRole
from app.schemas.report import ExperimentReport, FinalizeExperimentRequest
from app.services.report_service import ReportService

router = APIRouter(prefix="/reports", tags=["Reports"])


def get_report_service(db: AsyncSession = Depends(get_db)) -> ReportService:
    return ReportService(db)


@router.get("/experiments/{experiment_id}", response_model=ExperimentReport)
async def get_experiment_report(
    experiment_id: str,
    conversion_event_type: str = Query("conversion", description="Tracking event type"),
    start_date: datetime | None = Query(None, description="Start date"),
    end_date: datetime | None = Query(None, description="End date"),
    report_service: ReportService = Depends(get_report_service),
    _: User = Depends(require_role(UserRole.VIEWER)),
):
    """
    Получить отчет по эксперименту

    Требуется роль: VIEWER
    """
    report = await report_service.generate_report(
        experiment_id=experiment_id,
        conversion_event_type=conversion_event_type,
        start_date=start_date,
        end_date=end_date,
    )
    inc_runtime_metric("reports_generated_total", 1)
    return report


@router.post("/experiments/{experiment_id}/finalize", response_model=ExperimentReport)
async def finalize_experiment(
    experiment_id: str,
    request: FinalizeExperimentRequest,
    report_service: ReportService = Depends(get_report_service),
    user: User = Depends(require_role(UserRole.EXPERIMENTER)),
):
    """
    Завершить эксперимент

    Требуется роль: EXPERIMENTER
    """
    report = await report_service.finalize_experiment(
        experiment_id=experiment_id, request=request, user_id=user.id
    )
    inc_runtime_metric("report_finalizations_total", 1)
    return report
