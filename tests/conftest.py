from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api import main_router
from app.core.base import Base
from app.core.db import get_db
from app.core.dependencies import get_current_user
from app.core.exceptions import register_exception_handlers
from app.models.feature_flag import FeatureFlag
from app.models.user import User, UserRole
from app.schemas.feature_flag import FeatureFlagCreate
from app.services.approval_service import ApprovalService
from app.services.decision_service import DecisionService

TEST_DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5433/lotty_test"


@pytest.fixture(scope="function")
async def async_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Создать новую сессию базы данных для каждого теста."""
    # Создаем async engine
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
    )

    # Создаём все таблицы через Base.metadata
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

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
        await conn.run_sync(Base.metadata.drop_all)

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
async def create_admin(async_db_session: AsyncSession) -> User:

    user = User(
        email="fjoewoj@feoi.ru",
        hashed_password="hashed_password",
        role=UserRole.ADMIN,
    )

    async_db_session.add(user)
    await async_db_session.commit()
    await async_db_session.refresh(user)
    return user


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


@pytest.fixture
def approval_service():
    """Фикстура для инициализации сервиса с замоканными репозиториями."""
    db = AsyncMock()
    with (
        patch("app.services.approval_service.ApprovalRepository") as mock_appr_repo,
        patch("app.services.approval_service.ApproverGroupRepository") as mock_group_repo,
        patch("app.services.approval_service.UserRepository") as mock_user_repo,
        patch("app.services.approval_service.ExperimentRepository") as mock_exp_repo,
    ):

        service = ApprovalService(db)
        # Подменяем инстансы репозиториев внутри сервиса на моки
        service.approval_repo = mock_appr_repo()
        service.approver_group_repo = mock_group_repo()
        service.user_repo = mock_user_repo()
        service.experiment_repo = mock_exp_repo()
        yield service


@pytest.fixture
async def test_client(async_db_session: AsyncSession, create_admin: User) -> AsyncGenerator:
    """Создать async тестовый клиент с переопределениями зависимостей БД и авторизации."""
    from httpx import ASGITransport, AsyncClient

    test_app = FastAPI(title="A/B_app_test")
    register_exception_handlers(test_app)
    test_app.include_router(main_router)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield async_db_session

    async def override_get_current_user() -> User:
        return create_admin

    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_current_user] = override_get_current_user

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        yield client

    test_app.dependency_overrides.clear()
