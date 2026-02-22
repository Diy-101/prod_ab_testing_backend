from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, UserRole
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    def __init__(self, db: AsyncSession):
        super().__init__(User, db)

    async def get_by_id(self, user_id: str) -> User | None:
        """Получить пользователя по ID."""
        result = await self.db.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        """Получить пользователя по email."""
        result = await self.db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def get_active_users(self) -> list[User]:
        """Получить всех активных пользователей."""
        result = await self.db.execute(select(User).where(User.is_active == True))  # noqa: E712
        return list(result.scalars().all())

    async def get_admins(self) -> list[User]:
        """Получить всех администраторов."""
        result = await self.db.execute(select(User).where(User.role == UserRole.ADMIN))
        return list(result.scalars().all())
