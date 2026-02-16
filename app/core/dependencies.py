"""FastAPI dependencies для авторизации и аутентификации."""

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.user import User, UserRole
from app.services.auth_service import AuthService

# HTTPBearer схема для JWT токенов
security = HTTPBearer()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Получить текущего пользователя из JWT токена.

    Args:
        credentials: HTTP Bearer credentials
        db: Database session

    Returns:
        User: Текущий пользователь

    Raises:
        ApiHTTPException: Если токен невалидный или пользователь не найден
    """
    auth_service = AuthService(db)
    token = credentials.credentials
    return await auth_service.get_current_user(token)


def require_role(required_role: UserRole):
    """Dependency для проверки роли пользователя.

    Args:
        required_role: Требуемая роль

    Returns:
        Callable: Dependency function

    Example:
        @router.post("/experiments")
        async def create_experiment(
            current_user: User = Depends(require_role(UserRole.EXPERIMENTER))
        ):
            ...
    """

    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        # Admin имеет доступ ко всему
        if current_user.role == UserRole.ADMIN:
            return current_user

        # Иерархия ролей
        role_hierarchy = {
            UserRole.ADMIN: 4,
            UserRole.EXPERIMENTER: 3,
            UserRole.APPROVER: 2,
            UserRole.VIEWER: 1,
        }

        if role_hierarchy.get(current_user.role, 0) < role_hierarchy.get(required_role, 0):
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.PERMISSION_DENIED,
                message=f"Требуется роль: {required_role.value}",
            )

        return current_user

    return role_checker


async def get_current_active_admin(current_user: User = Depends(get_current_user)) -> User:
    """Dependency для проверки, что текущий пользователь - активный Admin."""
    if current_user.role != UserRole.ADMIN:
        raise ApiHTTPException(
            status_code=403,
            code=ErrorCode.PERMISSION_DENIED,
            message="Требуется роль: ADMIN",
        )
    return current_user
