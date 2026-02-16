from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base import Base


class BaseRepository[Model: Base]:
    def __init__(self, model: type[Model], db: AsyncSession):
        self.model = model
        self.db = db

    async def get(self, id: str) -> Model | None:
        result = await self.db.execute(select(self.model).where(self.model.id == id))
        return result.scalar_one_or_none()

    async def get_all(self, skip: int = 0, limit: int = 100) -> list[Model]:
        result = await self.db.execute(select(self.model).offset(skip).limit(limit))
        return list(result.scalars().all())

    async def create(self, obj: Model) -> Model:
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return obj

    async def update(self, obj: Model) -> Model:
        await self.db.commit()
        await self.db.refresh(obj)
        return obj

    async def delete(self, id: str) -> bool:
        obj = await self.get(id)
        if obj:
            await self.db.delete(obj)
            await self.db.commit()
            return True
        return False
