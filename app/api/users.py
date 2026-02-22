"""API endpoints для управления пользователями."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import get_current_active_admin, get_current_user
from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.user import UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse)
async def get_current_user_info(
    current_user: User = Depends(get_current_user),
):
    """Получить информацию о текущем пользователе.

    Требуется роль: VIEWER
    """
    return current_user


@router.get("", response_model=list[UserResponse])
async def list_users(
    _: User = Depends(get_current_active_admin),
    db: AsyncSession = Depends(get_db),
):
    """Получить список всех пользователей

    Требуется роль: ADMIN
    """
    user_repo = UserRepository(db)
    users = await user_repo.get_all()
    return users


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: str,
    user_data: UserUpdate,
    _: User = Depends(get_current_active_admin),
    db: AsyncSession = Depends(get_db),
):
    """Обновить пользователя

    Требуется роль: ADMIN
    """
    user_repo = UserRepository(db)
    user = await user_repo.get(user_id)

    if not user:
        raise ApiHTTPException(
            status_code=404,
            code=ErrorCode.USER_NOT_FOUND,
            message=f"Пользователь с ID {user_id} не найден",
        )

    # Обновление полей
    if user_data.email is not None:
        user.email = user_data.email
    if user_data.role is not None:
        user.role = user_data.role
    if user_data.is_active is not None:
        user.is_active = user_data.is_active

    updated_user = await user_repo.update(user)
    return updated_user


@router.delete("/{user_id}", response_model=UserResponse)
async def deactivate_user(
    user_id: str,
    _: User = Depends(get_current_active_admin),
    db: AsyncSession = Depends(get_db),
):
    """Деактивировать пользователя

    Требуется роль: ADMIN
    """
    user_repo = UserRepository(db)
    user = await user_repo.get(user_id)

    if not user:
        raise ApiHTTPException(
            status_code=404,
            code=ErrorCode.USER_NOT_FOUND,
            message=f"Пользователь с ID {user_id} не найден",
        )

    user.is_active = False
    updated_user = await user_repo.update(user)
    return updated_user
