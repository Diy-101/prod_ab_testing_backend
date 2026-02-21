from fastapi import APIRouter

from .approvals import router as approval_router
from .approver_groups import router as approver_group_router
from .auth import router as auth_router
from .events import router as events_router
from .experiments import router as experiments_router
from .flags import router as flags_router
from .users import router as users_router

main_router = APIRouter()
main_router.include_router(flags_router)
main_router.include_router(approval_router)
main_router.include_router(approver_group_router)
main_router.include_router(auth_router)
main_router.include_router(experiments_router)
main_router.include_router(users_router)
main_router.include_router(events_router)

__all__ = [
    "main_router",
    "flags_router",
    "approval_router",
    "approver_group_router",
    "auth_router",
    "experiments_router",
    "users_router",
    "events_router",
]
