from uuid import uuid4

from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    id: Mapped[str] = mapped_column(primary_key=True, default=lambda: str(uuid4()))

    def __repr__(self) -> str:
        columns = [f"{col.name}={getattr(self, col.name)!r}" for col in self.__table__.columns]
        return f"<{self.__class__.__name__} {', '.join(columns)}>"
