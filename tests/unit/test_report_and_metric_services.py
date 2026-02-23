from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.experiment import ExperimentStatus
from app.models.user import UserRole
from app.schemas.report import FinalizeExperimentRequest
from app.services.metric_service import MetricService
from app.services.report_service import ReportService


@pytest.mark.asyncio
async def test_finalize_experiment_forbidden_for_non_owner():
    service = ReportService(AsyncMock())
    service.user_repo = SimpleNamespace(
        get_by_id=AsyncMock(return_value=SimpleNamespace(id="user-2", role=UserRole.EXPERIMENTER))
    )  # type: ignore
    service.experiment_repo = SimpleNamespace(
        get_by_id=AsyncMock(
            return_value=SimpleNamespace(
                id="exp-1",
                created_by_id="user-1",
                description=None,
                current_version=SimpleNamespace(
                    status=ExperimentStatus.ACTIVE,
                    finished_at=None,
                    resolution=None,
                ),
            )
        )
    )  # type: ignore

    with pytest.raises(ApiHTTPException) as exc:
        await service.finalize_experiment(
            "exp-1",
            FinalizeExperimentRequest(resolution="rollback", reason="reason"),
            "user-2",
        )

    assert exc.value.status_code == 403
    assert exc.value.api_code == ErrorCode.FORBIDDEN


@pytest.mark.asyncio
async def test_execute_metric_query_binds_default_start_and_end(monkeypatch):
    service = ReportService(AsyncMock())
    fake_clickhouse = SimpleNamespace(fetch=AsyncMock(return_value=[]))

    async def _fake_get_clickhouse():
        return fake_clickhouse

    monkeypatch.setattr("app.services.report_service.get_clickhouse", _fake_get_clickhouse)

    await service._execute_metric_query(
        query_template=(
            "SELECT * FROM events "
            "WHERE experiment_id = %(exp_id)s "
            "AND timestamp >= %(start)s "
            "AND timestamp < %(end)s "
            "{{conditions}}"
        ),
        experiment_id="exp-1",
        start_date=None,
        end_date=None,
        include_bucket=False,
        requires_exposure=False,
        use_first_exposure_only=False,
        event_type_filter=[],
    )

    assert fake_clickhouse.fetch.await_count == 1
    _, kwargs = fake_clickhouse.fetch.await_args
    params = kwargs["params"]
    assert params["exp_id"] == "exp-1"
    assert "start" in params
    assert "end" in params


@pytest.mark.asyncio
async def test_delete_metric_rejects_when_metric_is_referenced():
    service = MetricService(AsyncMock())
    service.metric_repository = SimpleNamespace(
        is_metric_used=AsyncMock(return_value=True),
        delete_metric=AsyncMock(),
    )  # type: ignore

    with pytest.raises(ApiHTTPException) as exc:
        await service.delete_metric("metric-1")

    assert exc.value.status_code == 400
    assert exc.value.api_code == ErrorCode.BAD_REQUEST
    service.metric_repository.delete_metric.assert_not_called()  # type: ignore


def test_prepare_metric_query_bucket_replacement_for_series_is_valid():
    template = """
SELECT
  {{bucket}}
  variant_id,
  uniqExact(subject_id) AS user_value,
  count() AS event_value
FROM events
WHERE experiment_id = %(exp_id)s
GROUP BY variant_id {{bucket}}
""".strip()

    query = ReportService._prepare_metric_query(
        query_template=template,
        include_bucket=True,
        requires_exposure=False,
        use_first_exposure_only=False,
        event_type_filter=[],
    )

    assert "toStartOfWeek(timestamp) as bucket," in query
    assert "GROUP BY variant_id, bucket" in query
    assert "GROUP BY variant_id toStartOfWeek" not in query
