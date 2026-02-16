from fastapi import APIRouter

from .flags import router as flags_router

main_router = APIRouter()
main_router.include_router(flags_router)

__all__ = ["main_router"]
