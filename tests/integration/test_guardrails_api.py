import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.experiment import Experiment, ExperimentStatus, ExperimentVersion, Variant
from app.models.feature_flag import FeatureFlag, FlagValueType
from app.models.guardrail import GuardrailAction
from app.models.metric import Metric, MetricType
from app.models.user import User

pytestmark = pytest.mark.asyncio


async def test_create_and_get_guardrail(
    test_client: AsyncClient,
    create_admin: User,
    async_db_session: AsyncSession,
):
    """Тест создания и получения Guardrail."""
    flag = FeatureFlag(
        key="flag_guardrail",
        value_type=FlagValueType.STRING,
        default_value="a",
        description="guardrail flag",
    )
    async_db_session.add(flag)
    await async_db_session.flush()

    metric = Metric(
        name="error_rate",
        metric_type=MetricType.RATIO,
        clickhouse_query_template="SELECT 1 as user_value, 1 as event_value, 'v' as variant_id",
        higher_is_bad=True,
        requires_exposure=True,
        use_first_exposure_only=False,
        event_type_filter=[],
    )
    async_db_session.add(metric)
    await async_db_session.flush()

    exp = Experiment(
        id=str(uuid.uuid4()),
        name="Guardrail Exp",
        flag_key=flag.key,
        created_by_id=create_admin.id,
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
        created_by_id=create_admin.id,
    )
    variant = Variant(
        id=str(uuid.uuid4()),
        experiment_version_id=version.id,
        name="A",
        value=flag.default_value,
        weight=100,
        is_control=True,
    )
    version.variants = [variant]
    async_db_session.add(version)
    await async_db_session.flush()
    exp.current_version = version

    await async_db_session.commit()

    payload = {
        "experiment_id": exp.id,
        "metric_name": "error_rate",
        "threshold": 5.0,
        "window_minutes": 10,
        "action": GuardrailAction.ROLLBACK.value,
    }

    # POST
    resp = await test_client.post("/api/v1/guardrails/", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["experiment_id"] == exp.id
    assert data["metric_name"] == "error_rate"
    assert data["threshold"] == 5.0
    assert data["window_minutes"] == 10
    assert data["action"] == "ROLLBACK"

    guardrail_id = data["id"]

    # GET
    resp = await test_client.get(f"/api/v1/guardrails/experiment/{exp.id}")
    assert resp.status_code == 200
    list_data = resp.json()
    assert len(list_data) == 1
    assert list_data[0]["id"] == guardrail_id

    # DELETE
    resp = await test_client.delete(f"/api/v1/guardrails/{guardrail_id}")
    assert resp.status_code == 204

    # GET again (should be empty)
    resp = await test_client.get(f"/api/v1/guardrails/experiment/{exp.id}")
    assert resp.status_code == 200
    assert len(resp.json()) == 0
