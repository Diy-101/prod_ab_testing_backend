"""Общие фикстуры для всех тестов."""

from collections.abc import AsyncGenerator, Generator
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api import main_router
from app.core.db import get_db
from app.core.dependencies import get_current_user
from app.core.exceptions import register_exception_handlers
from app.models.feature_flag import FeatureFlag
from app.models.user import UserRole
from app.schemas.feature_flag import FeatureFlagCreate
from app.services.decision_service import DecisionService

# URL тестовой базы данных (SQLite в памяти)
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="function")
async def async_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Создать новую сессию базы данных для каждого теста."""
    # Создаем async engine
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        connect_args={"check_same_thread": False},
    )

    # Создаем таблицу FeatureFlag вручную (чтобы не грузить все таблицы через Base.metadata)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                """
            CREATE TABLE feature_flags (
                id TEXT PRIMARY KEY,
                key TEXT NOT NULL UNIQUE,
                default_value TEXT NOT NULL,
                description TEXT,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            )
        """
            )
        )
        await conn.execute(text("CREATE INDEX ix_feature_flags_key ON feature_flags (key)"))

    # Создаем фабрику сессий
    async_session_maker = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    # Отдаем сессию в тест
    async with async_session_maker() as session:
        yield session

    # Очистка: удаляем таблицу
    async with engine.begin() as conn:
        await conn.execute(text("DROP TABLE IF EXISTS feature_flags"))

    await engine.dispose()


@pytest.fixture
def sample_flag_data() -> FeatureFlagCreate:
    """Фикстура-фабрика для тестовых данных флага."""
    return FeatureFlagCreate(
        key="test_feature",
        default_value="true",
        description="Test feature flag",
    )


@pytest.fixture
async def created_flag(
    async_db_session: AsyncSession,
    sample_flag_data: FeatureFlagCreate,
) -> FeatureFlag:
    """Создать и вернуть флаг в базе данных."""
    from app.services.flags_service import FeatureFlagService

    service = FeatureFlagService(async_db_session)
    flag = await service.create_flag(sample_flag_data)
    await async_db_session.commit()
    await async_db_session.refresh(flag)
    return flag


@pytest.fixture
def service():
    db = AsyncMock()
    with (
        patch("app.services.decision_service.FeatureFlagRepository"),
        patch("app.services.decision_service.ExperimentRepository"),
        patch("app.services.decision_service.DecisionRepository"),
    ):
        return DecisionService(db)


@pytest.fixture(scope="function")
def test_client(async_db_session: AsyncSession) -> Generator[TestClient, None, None]:
    """Создать тестовый клиент с переопределениями зависимостей БД и авторизации."""
    test_app = FastAPI(title="A/B_app_test")
    register_exception_handlers(test_app)
    test_app.include_router(main_router)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield async_db_session

    class TestAdminUser:
        role = UserRole.ADMIN

    async def override_get_current_user() -> TestAdminUser:
        return TestAdminUser()

    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_current_user] = override_get_current_user

    with TestClient(test_app) as client:
        yield client

    test_app.dependency_overrides.clear()
