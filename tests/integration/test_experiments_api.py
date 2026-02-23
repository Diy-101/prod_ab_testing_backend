import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.models.experiment import Experiment, ExperimentStatus, ExperimentVersion, Variant
from app.models.feature_flag import FeatureFlag
from app.models.metric import Metric, MetricType
from app.models.user import User

pytestmark = pytest.mark.asyncio


async def test_create_experiment(
    test_client: AsyncClient,
    created_flag: FeatureFlag,
    create_experimenter: User,
    async_db_session: AsyncSession,
):
    """Тест успешного создания эксперимента."""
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

    app: FastAPI = test_client._transport.app  # type: ignore

    async def override_get_current_user() -> User:
        return create_experimenter

    app.dependency_overrides[get_current_user] = override_get_current_user

    data = {
        "name": "New Test Experiment",
        "flag_key": created_flag.key,
        "traffic_percentage": 100,
        "target_metrics": ["metric-main"],
        "auxiliary_metrics": [],
        "stop_metrics": [],
        "variants": [
            {
                "name": "A",
                "value": created_flag.default_value,
                "weight": 50,
                "is_control": True,
            },
            {"name": "B", "value": "false", "weight": 50, "is_control": False},
        ],
    }

    response = await test_client.post("/api/v1/experiments", json=data)
    assert response.status_code == 201

    resp_data = response.json()
    assert resp_data["name"] == "New Test Experiment"
    assert resp_data["flag_key"] == created_flag.key
    assert resp_data["current_version"]["status"] == ExperimentStatus.DRAFT.value
    assert len(resp_data["current_version"]["variants"]) == 2

    app.dependency_overrides.pop(get_current_user, None)


async def test_list_experiments(test_client: AsyncClient, create_pending_experiment: Experiment):
    """Тест получения списка экспериментов."""
    response = await test_client.get("/api/v1/experiments")
    assert response.status_code == 200

    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert data[0]["id"] == create_pending_experiment.id


async def test_get_experiment(test_client: AsyncClient, create_pending_experiment: Experiment):
    """Тест получения эксперимента по ID."""
    response = await test_client.get(f"/api/v1/experiments/{create_pending_experiment.id}")
    assert response.status_code == 200

    data = response.json()
    assert data["id"] == create_pending_experiment.id
    assert data["current_version"]["status"] == ExperimentStatus.PENDING_APPROVAL.value


async def test_update_experiment_draft(
    test_client: AsyncClient,
    created_flag: FeatureFlag,
    create_experimenter: User,
    async_db_session: AsyncSession,
):
    """Тест обновления эксперимента в статусе DRAFT."""
    import uuid

    metric = Metric(
        name="metric-main-update",
        metric_type=MetricType.COUNT,
        clickhouse_query_template="SELECT 1 AS user_value, 1 AS event_value, 'v' AS variant_id",
        higher_is_bad=False,
        requires_exposure=False,
        use_first_exposure_only=False,
        event_type_filter=[],
    )
    async_db_session.add(metric)
    await async_db_session.flush()

    exp = Experiment(
        id=str(uuid.uuid4()),
        name="Draft",
        flag_key=created_flag.key,
        created_by_id=create_experimenter.id,
    )
    async_db_session.add(exp)
    await async_db_session.flush()

    version = ExperimentVersion(
        id=str(uuid.uuid4()),
        experiment_id=exp.id,
        version=1,
        status=ExperimentStatus.DRAFT,
        traffic_percentage=100,
        target_metric_id=metric.id,
        salt="salt",
        created_by_id=create_experimenter.id,
    )
    version.variants = [
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="A",
            value=created_flag.default_value,
            weight=50,
            is_control=True,
        ),
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="B",
            value="false",
            weight=50,
            is_control=False,
        ),
    ]
    async_db_session.add(version)
    await async_db_session.flush()
    exp.current_version = version
    await async_db_session.commit()
    await async_db_session.refresh(exp)

    app: FastAPI = test_client._transport.app  # type: ignore

    async def override_get_current_user() -> User:
        return create_experimenter

    app.dependency_overrides[get_current_user] = override_get_current_user

    update_data = {"name": "Updated Draft"}
    response = await test_client.put(f"/api/v1/experiments/{exp.id}", json=update_data)
    assert response.status_code == 200

    data = response.json()
    assert data["name"] == "Updated Draft"
    assert data["current_version"]["traffic_percentage"] == 100

    app.dependency_overrides.pop(get_current_user, None)


async def test_update_experiment_not_draft_fails(
    test_client: AsyncClient, create_pending_experiment: Experiment
):
    """Тест: нельзя обновить эксперимент не в DRAFT."""
    update_data = {"name": "Should Fail"}
    response = await test_client.put(
        f"/api/v1/experiments/{create_pending_experiment.id}", json=update_data
    )
    assert response.status_code == 400


async def test_submit_experiment(
    test_client: AsyncClient,
    created_flag: FeatureFlag,
    create_experimenter: User,
    async_db_session: AsyncSession,
):
    """Тест отправки на ревью (из DRAFT в PENDING_APPROVAL)."""
    import uuid

    metric = Metric(
        name="metric-submit",
        metric_type=MetricType.COUNT,
        clickhouse_query_template="SELECT 1 AS user_value, 1 AS event_value, 'v' AS variant_id",
        higher_is_bad=False,
        requires_exposure=False,
        use_first_exposure_only=False,
        event_type_filter=[],
    )
    async_db_session.add(metric)
    await async_db_session.flush()

    exp = Experiment(
        id=str(uuid.uuid4()),
        name="Draft for submit",
        flag_key=created_flag.key,
        created_by_id=create_experimenter.id,
    )
    async_db_session.add(exp)
    await async_db_session.flush()

    version = ExperimentVersion(
        id=str(uuid.uuid4()),
        experiment_id=exp.id,
        version=1,
        status=ExperimentStatus.DRAFT,
        traffic_percentage=100,
        target_metric_id=metric.id,
        salt="salt",
        created_by_id=create_experimenter.id,
    )
    version.variants = [
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="A",
            value=created_flag.default_value,
            weight=50,
            is_control=True,
        ),
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="B",
            value="false",
            weight=50,
            is_control=False,
        ),
    ]
    async_db_session.add(version)
    await async_db_session.flush()
    exp.current_version = version
    await async_db_session.commit()
    await async_db_session.refresh(exp)

    app: FastAPI = test_client._transport.app  # type: ignore

    async def override_get_current_user() -> User:
        return create_experimenter

    app.dependency_overrides[get_current_user] = override_get_current_user

    response = await test_client.post(f"/api/v1/experiments/{exp.id}/submit")
    assert response.status_code == 204

    # Проверяем статус в базе
    await async_db_session.refresh(version)
    assert version.status == ExperimentStatus.PENDING_APPROVAL

    app.dependency_overrides.pop(get_current_user, None)


async def test_launch_experiment(
    test_client: AsyncClient,
    created_flag: FeatureFlag,
    create_experimenter: User,
    create_admin: User,
    async_db_session: AsyncSession,
):
    """Тест запуска эксперимента (из APPROVED в ACTIVE)."""
    import uuid

    from app.models.approval import Approval, ApprovalStatus
    from app.models.approver_group import ApproverGroup

    metric = Metric(
        name="metric-launch",
        metric_type=MetricType.COUNT,
        clickhouse_query_template="SELECT 1 AS user_value, 1 AS event_value, 'v' AS variant_id",
        higher_is_bad=False,
        requires_exposure=False,
        use_first_exposure_only=False,
        event_type_filter=[],
    )
    async_db_session.add(metric)
    await async_db_session.flush()

    group = ApproverGroup(experimenter_id=create_experimenter.id, min_approvals_required=1)
    group.approvers.append(create_admin)
    async_db_session.add(group)
    await async_db_session.flush()

    exp = Experiment(
        id=str(uuid.uuid4()),
        name="Approved for launch",
        flag_key=created_flag.key,
        created_by_id=create_experimenter.id,
    )
    async_db_session.add(exp)
    await async_db_session.flush()

    version = ExperimentVersion(
        id=str(uuid.uuid4()),
        experiment_id=exp.id,
        version=1,
        status=ExperimentStatus.APPROVED,
        traffic_percentage=100,
        target_metric_id=metric.id,
        salt="salt",
        created_by_id=create_experimenter.id,
    )
    version.variants = [
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="A",
            value=created_flag.default_value,
            weight=50,
            is_control=True,
        ),
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="B",
            value="false",
            weight=50,
            is_control=False,
        ),
    ]
    async_db_session.add(version)
    await async_db_session.flush()
    exp.current_version = version

    approval = Approval(
        experiment_id=exp.id,
        approver_id=create_admin.id,
        status=ApprovalStatus.APPROVED,
    )
    async_db_session.add(approval)
    await async_db_session.commit()

    app: FastAPI = test_client._transport.app  # type: ignore

    async def override_get_current_user() -> User:
        return create_experimenter

    app.dependency_overrides[get_current_user] = override_get_current_user

    response = await test_client.post(f"/api/v1/experiments/{exp.id}/launch")
    assert response.status_code == 204

    await async_db_session.refresh(version)
    assert version.status == ExperimentStatus.ACTIVE

    app.dependency_overrides.pop(get_current_user, None)


async def test_pause_and_resume_experiment(
    test_client: AsyncClient,
    created_flag: FeatureFlag,
    create_experimenter: User,
    async_db_session: AsyncSession,
):
    """Тест паузы и возобновления эксперимента."""
    import uuid

    metric = Metric(
        name="metric-pause",
        metric_type=MetricType.COUNT,
        clickhouse_query_template="SELECT 1 AS user_value, 1 AS event_value, 'v' AS variant_id",
        higher_is_bad=False,
        requires_exposure=False,
        use_first_exposure_only=False,
        event_type_filter=[],
    )
    async_db_session.add(metric)
    await async_db_session.flush()

    exp = Experiment(
        id=str(uuid.uuid4()),
        name="Active exp",
        flag_key=created_flag.key,
        created_by_id=create_experimenter.id,
    )
    async_db_session.add(exp)
    await async_db_session.flush()

    version = ExperimentVersion(
        id=str(uuid.uuid4()),
        experiment_id=exp.id,
        version=1,
        status=ExperimentStatus.ACTIVE,
        traffic_percentage=100,
        target_metric_id=metric.id,
        salt="salt",
        created_by_id=create_experimenter.id,
    )
    version.variants = [
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="A",
            value=created_flag.default_value,
            weight=50,
            is_control=True,
        ),
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="B",
            value="false",
            weight=50,
            is_control=False,
        ),
    ]
    async_db_session.add(version)
    await async_db_session.flush()
    exp.current_version = version
    await async_db_session.commit()
    await async_db_session.refresh(exp)

    app: FastAPI = test_client._transport.app  # type: ignore

    async def override_get_current_user() -> User:
        return create_experimenter

    app.dependency_overrides[get_current_user] = override_get_current_user

    # Pause
    response = await test_client.post(f"/api/v1/experiments/{exp.id}/pause")
    assert response.status_code == 204
    await async_db_session.refresh(version)
    assert version.status == ExperimentStatus.PAUSED

    # Resume
    response = await test_client.post(f"/api/v1/experiments/{exp.id}/resume")
    assert response.status_code == 204
    await async_db_session.refresh(version)
    assert version.status == ExperimentStatus.ACTIVE  # type: ignore[comparison-overlap]

    app.dependency_overrides.pop(get_current_user, None)


async def test_finish_experiment(
    test_client: AsyncClient,
    created_flag: FeatureFlag,
    create_experimenter: User,
    async_db_session: AsyncSession,
):
    """Тест завершения эксперимента."""
    import uuid

    metric = Metric(
        name="metric-finish",
        metric_type=MetricType.COUNT,
        clickhouse_query_template="SELECT 1 AS user_value, 1 AS event_value, 'v' AS variant_id",
        higher_is_bad=False,
        requires_exposure=False,
        use_first_exposure_only=False,
        event_type_filter=[],
    )
    async_db_session.add(metric)
    await async_db_session.flush()

    exp = Experiment(
        id=str(uuid.uuid4()),
        name="Active exp to finish",
        flag_key=created_flag.key,
        created_by_id=create_experimenter.id,
    )
    async_db_session.add(exp)
    await async_db_session.flush()

    version = ExperimentVersion(
        id=str(uuid.uuid4()),
        experiment_id=exp.id,
        version=1,
        status=ExperimentStatus.ACTIVE,
        traffic_percentage=100,
        target_metric_id=metric.id,
        salt="salt",
        created_by_id=create_experimenter.id,
    )
    version.variants = [
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="A",
            value=created_flag.default_value,
            weight=50,
            is_control=True,
        ),
        Variant(
            id=str(uuid.uuid4()),
            experiment_version_id=version.id,
            name="B",
            value="false",
            weight=50,
            is_control=False,
        ),
    ]
    async_db_session.add(version)
    await async_db_session.flush()
    exp.current_version = version
    await async_db_session.commit()
    await async_db_session.refresh(exp)

    app: FastAPI = test_client._transport.app  # type: ignore

    async def override_get_current_user() -> User:
        return create_experimenter

    app.dependency_overrides[get_current_user] = override_get_current_user

    response = await test_client.post(
        f"/api/v1/experiments/{exp.id}/finish",
        json={"resolution": "NO_EFFECT", "finish_comment": "no effect"},
    )
    assert response.status_code == 204

    await async_db_session.refresh(version)
    assert version.status == ExperimentStatus.FINISHED
    assert version.finished_at is not None

    app.dependency_overrides.pop(get_current_user, None)
