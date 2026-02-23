from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api import main_router
from app.core.base import Base
from app.core.db import get_db
from app.core.dependencies import get_current_user
from app.core.exceptions import register_exception_handlers
from app.models import Decision
from app.models.approval import Approval, ApprovalStatus
from app.models.approver_group import ApproverGroup
from app.models.experiment import Experiment, ExperimentStatus
from app.models.feature_flag import FeatureFlag, FlagValueType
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

    # Очистка: полный сброс схемы (есть циклические FK)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))

    await engine.dispose()


@pytest.fixture
def sample_flag_data() -> FeatureFlagCreate:
    """Фикстура-фабрика для тестовых данных флага."""
    return FeatureFlagCreate(
        key="test_feature",
        value_type=FlagValueType.STRING,
        default_value="true",
        description="Test feature flag",
    )


@pytest.fixture
async def create_admin(async_db_session: AsyncSession) -> User:
    import uuid

    user = User(
        email=f"admin_{uuid.uuid4()}@example.com",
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
async def create_experimenter(async_db_session: AsyncSession) -> User:
    """Создает пользователя-экспериментатора."""
    user = User(
        email="experimenter_test@test.com",
        hashed_password="hashed_password",
        role=UserRole.EXPERIMENTER,
    )
    async_db_session.add(user)
    await async_db_session.commit()
    await async_db_session.refresh(user)
    return user


@pytest.fixture
async def create_approver_group(
    async_db_session: AsyncSession, create_experimenter: User, create_admin: User
) -> ApproverGroup:
    """Создает группу аппруверов, состоящую из администратора (текущего юзера)."""
    group = ApproverGroup(
        experimenter_id=create_experimenter.id,
        min_approvals_required=1,
    )
    # Администратор(из фикстуры, которая используется в test_client) будет аппрувером
    group.approvers.append(create_admin)
    async_db_session.add(group)
    await async_db_session.commit()
    await async_db_session.refresh(group)
    return group


@pytest.fixture
async def create_pending_experiment(
    async_db_session: AsyncSession,
    create_experimenter: User,
    created_flag: FeatureFlag,
    create_approver_group: ApproverGroup,
) -> Experiment:
    """Создает эксперимент, ожидающий подтверждения."""
    from app.models.experiment import ExperimentVersion, Variant
    from app.models.metric import Metric, MetricType

    metric = Metric(
        name="metric-main",
        metric_type=MetricType.COUNT,
        clickhouse_query_template="SELECT 1 AS user_value, 1 AS event_value, 'v' AS variant_id",
        higher_is_bad=False,
        requires_exposure=False,
        use_first_exposure_only=False,
        event_type_filter=[],
    )
    async_db_session.add(metric)
    await async_db_session.flush()

    experiment = Experiment(
        name="Integration Test Experiment",
        description="Integration Test Experiment Description",
        flag_key=created_flag.key,
        created_by_id=create_experimenter.id,
    )
    async_db_session.add(experiment)
    await async_db_session.flush()

    version = ExperimentVersion(
        experiment_id=experiment.id,
        version=1,
        status=ExperimentStatus.PENDING_APPROVAL,
        traffic_percentage=100,
        targeting_rules=None,
        target_metric_id=metric.id,
        salt="random_salt_123",
        created_by_id=create_experimenter.id,
    )
    version.variants = [
        Variant(
            name="A",
            value=created_flag.default_value,
            weight=50,
            is_control=True,
        ),
        Variant(
            name="B",
            value="false",
            weight=50,
            is_control=False,
        ),
    ]

    async_db_session.add(version)
    await async_db_session.flush()

    experiment.current_version = version
    await async_db_session.commit()
    await async_db_session.refresh(experiment)
    return experiment


@pytest.fixture
async def create_pending_approval(
    async_db_session: AsyncSession,
    create_pending_experiment: Experiment,
    create_admin: User,
    create_approver_group: ApproverGroup,
) -> Approval:
    """Создает запрос на одобрение для администратора (тестового пользователя)."""
    approval = Approval(
        experiment_id=create_pending_experiment.id,
        approver_id=create_admin.id,
        status=ApprovalStatus.PENDING,
    )
    async_db_session.add(approval)
    await async_db_session.commit()
    await async_db_session.refresh(approval)
    await async_db_session.refresh(approval, attribute_names=["experiment"])
    return approval


@pytest.fixture
async def create_decision(
    async_db_session: AsyncSession,
    create_pending_approval: Approval,
) -> Decision:
    """Создает решение для администратора"""
    decision = Decision(
        subject_id=create_pending_approval.approver_id,
        flag_key=create_pending_approval.experiment.flag_key,
        experiment_id=create_pending_approval.experiment_id,
        variant_id=None,
        value="true",
        is_default=False,
        context=None,
    )
    async_db_session.add(decision)
    await async_db_session.commit()
    await async_db_session.refresh(decision)
    return decision


@pytest.fixture
def decision_service():
    db = AsyncMock()
    with (
        patch("app.services.decision_service.FeatureFlagRepository") as mock_feature_flag_repo,
        patch("app.services.decision_service.ExperimentRepository") as mock_experiment_repo,
        patch("app.services.decision_service.DecisionRepository") as mock_decision_repo,
    ):
        service = DecisionService(db)

        service.feature_flag_repository = mock_feature_flag_repo()
        service.experiment_repository = mock_experiment_repo()
        service.decision_repository = mock_decision_repo()
        yield service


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
    from httpx import ASGITransport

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
