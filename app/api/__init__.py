from fastapi import APIRouter

from app.api.approvals import router as approvals_router
from app.api.approver_groups import router as approver_groups_router
from app.api.auth import router as auth_router
from app.api.decide import router as decide_router
from app.api.events import router as events_router
from app.api.experiments import router as experiments_router
from app.api.flags import router as flags_router
from app.api.guardrails import router as guardrails_router
from app.api.metrics import router as metrics_router
from app.api.notifications import router as notifications_router
from app.api.reports import router as reports_router
from app.api.users import router as users_router

main_router = APIRouter(prefix="/api/v1")

main_router.include_router(auth_router)
main_router.include_router(users_router)
main_router.include_router(flags_router)
main_router.include_router(experiments_router)
main_router.include_router(decide_router)
main_router.include_router(events_router)
main_router.include_router(approvals_router)
main_router.include_router(approver_groups_router)
main_router.include_router(reports_router)
main_router.include_router(guardrails_router)
main_router.include_router(metrics_router)
main_router.include_router(notifications_router)

__all__ = [
    "main_router",
    "approvals_router",
    "approver_groups_router",
    "auth_router",
    "experiments_router",
    "users_router",
    "flags_router",
    "events_router",
    "decide_router",
    "metrics_router",
    "notifications_router",
]
