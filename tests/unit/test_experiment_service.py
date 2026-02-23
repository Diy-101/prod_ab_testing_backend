from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.experiment import (
    Experiment,
    ExperimentResolution,
    ExperimentStatus,
    ExperimentVersion,
)
from app.models.feature_flag import FlagValueType
from app.models.metric import Metric, MetricType
from app.models.user import UserRole
from app.schemas.experiment import (
    ExperimentCreate,
    ExperimentFinish,
    ExperimentUpdate,
    VariantCreate,
)
from app.services.experiment_service import ExperimentService


@pytest.fixture
def experiment_service():
    db = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.flush = AsyncMock()
    db.execute = AsyncMock()
    db.add = MagicMock()
    with (
        patch("app.services.experiment_service.ExperimentRepository"),
        patch("app.services.experiment_service.FeatureFlagRepository"),
        patch("app.services.experiment_service.ApprovalService"),
        patch("app.services.experiment_service.UserRepository"),
    ):
        return ExperimentService(db)


def _make_version(
    status: ExperimentStatus = ExperimentStatus.DRAFT,
    traffic_percentage: int = 100,
    target_metric_id: str = "metric-1",
    variants: list | None = None,
):
    if variants is None:
        variants = [
            SimpleNamespace(id="v1", name="A", value="a", weight=50, is_control=True),
            SimpleNamespace(id="v2", name="B", value="b", weight=50, is_control=False),
        ]
    return SimpleNamespace(
        id="ver-1",
        version=1,
        status=status,
        traffic_percentage=traffic_percentage,
        targeting_rules={"dsl": "user.country == 'RU'"},
        target_metric_id=target_metric_id,
        other_metrics=[],
        stop_metrics=[],
        salt="salt",
        created_by_id="creator",
        started_at=None,
        finished_at=None,
        resolution=None,
        winner_variant_id=None,
        finish_comment=None,
        variants=variants,
    )


def _make_experiment(current_version: ExperimentVersion | None = None):
    exp = MagicMock(spec=Experiment)
    exp.id = "exp-1"
    exp.name = "Test Exp"
    exp.flag_key = "flag"
    exp.created_by_id = "creator"
    exp.current_version = current_version
    exp.versions = []
    return exp


class TestExperimentService:
    class TestTransitions:
        @pytest.mark.parametrize(
            "current_status, target_status, expected_success",
            [
                (ExperimentStatus.DRAFT, ExperimentStatus.PENDING_APPROVAL, True),
                (ExperimentStatus.APPROVED, ExperimentStatus.ACTIVE, True),
                (ExperimentStatus.ACTIVE, ExperimentStatus.FINISHED, True),
                (ExperimentStatus.DRAFT, ExperimentStatus.ACTIVE, False),
                (ExperimentStatus.ACTIVE, ExperimentStatus.DRAFT, False),
            ],
        )
        def test_transition(
            self, experiment_service, current_status, target_status, expected_success
        ):
            version = SimpleNamespace(status=current_status)
            if expected_success:
                experiment_service._transition(version, target_status)
                assert version.status == target_status
            else:
                with pytest.raises(ApiHTTPException) as exc:
                    experiment_service._transition(version, target_status)
                assert exc.value.status_code == 409
                assert exc.value.api_code == ErrorCode.EXPERIMENT_INVALID_STATUS_TRANSITION

    @pytest.mark.asyncio
    class TestCreateExperiment:
        async def test_create_success(self, experiment_service):
            flag_repo = experiment_service.flag_repo
            exp_repo = experiment_service.experiment_repo
            user_repo = experiment_service.user_repo

            user_repo.get = AsyncMock(
                return_value=SimpleNamespace(id="creator", role=UserRole.EXPERIMENTER)
            )
            flag_repo.get_by_key = AsyncMock(
                return_value=SimpleNamespace(
                    key="flag", value_type=FlagValueType.STRING, default_value="a"
                )
            )
            exp_repo.has_active_for_flag = AsyncMock(return_value=False)

            experiment_service.get_experiment = AsyncMock(return_value=MagicMock(spec=Experiment))

            experiment_service._load_metrics_by_names = AsyncMock(
                return_value=[
                    Metric(
                        id="metric-1",
                        name="metric-main",
                        metric_type=MetricType.COUNT,
                        clickhouse_query_template="select 1",
                        higher_is_bad=False,
                    )
                ]
            )

            data = ExperimentCreate(
                name="Test",
                flag_key="flag",
                traffic_percentage=100,
                targeting_rules=None,
                target_metrics=["metric-main"],
                auxiliary_metrics=[],
                stop_metrics=[],
                variants=[
                    VariantCreate(name="A", value="a", weight=50, is_control=True),
                    VariantCreate(name="B", value="b", weight=50, is_control=False),
                ],
            )

            await experiment_service.create_experiment(data, "creator")

            created = next(
                call.args[0]
                for call in experiment_service.db.add.call_args_list
                if isinstance(call.args[0], Experiment)
            )
            assert created.current_version.version == 1
            assert created.current_version.status == ExperimentStatus.DRAFT
            assert len(created.current_version.variants) == 2

        @pytest.mark.parametrize(
            "variants, traffic_percentage, expected_code",
            [
                (
                    [VariantCreate(name="A", value="a", weight=50, is_control=True)],
                    100,
                    ErrorCode.EXPERIMENT_WEIGHTS_INVALID,
                ),
                (
                    [
                        VariantCreate(name="A", value="a", weight=50, is_control=True),
                        VariantCreate(name="A", value="b", weight=50, is_control=False),
                    ],
                    100,
                    ErrorCode.VARIANT_NAME_DUPLICATE,
                ),
                (
                    [
                        VariantCreate(name="A", value="a", weight=50, is_control=True),
                        VariantCreate(name="B", value="b", weight=50, is_control=True),
                    ],
                    100,
                    ErrorCode.BAD_REQUEST,
                ),
            ],
        )
        async def test_create_validation_errors(
            self, experiment_service, variants, traffic_percentage, expected_code
        ):
            flag_repo = experiment_service.flag_repo
            exp_repo = experiment_service.experiment_repo
            user_repo = experiment_service.user_repo

            user_repo.get = AsyncMock(
                return_value=SimpleNamespace(id="creator", role=UserRole.EXPERIMENTER)
            )
            flag_repo.get_by_key = AsyncMock(
                return_value=SimpleNamespace(
                    key="flag", value_type=FlagValueType.STRING, default_value="a"
                )
            )
            exp_repo.has_active_for_flag = AsyncMock(return_value=False)
            experiment_service._load_metrics_by_names = AsyncMock(
                return_value=[
                    Metric(
                        id="metric-1",
                        name="metric-main",
                        metric_type=MetricType.COUNT,
                        clickhouse_query_template="select 1",
                        higher_is_bad=False,
                    )
                ]
            )

            data = ExperimentCreate(
                name="Test",
                flag_key="flag",
                traffic_percentage=traffic_percentage,
                targeting_rules=None,
                target_metrics=["metric-main"],
                auxiliary_metrics=[],
                stop_metrics=[],
                variants=variants,
            )

            with pytest.raises(ApiHTTPException) as exc:
                await experiment_service.create_experiment(data, "creator")
            assert exc.value.api_code == expected_code

        async def test_create_requires_target_metric(self, experiment_service):
            flag_repo = experiment_service.flag_repo
            exp_repo = experiment_service.experiment_repo
            user_repo = experiment_service.user_repo

            user_repo.get = AsyncMock(
                return_value=SimpleNamespace(id="creator", role=UserRole.EXPERIMENTER)
            )
            flag_repo.get_by_key = AsyncMock(
                return_value=SimpleNamespace(
                    key="flag", value_type=FlagValueType.STRING, default_value="a"
                )
            )
            exp_repo.has_active_for_flag = AsyncMock(return_value=False)

            data = ExperimentCreate(
                name="Test",
                flag_key="flag",
                traffic_percentage=100,
                targeting_rules=None,
                target_metrics=None,
                auxiliary_metrics=[],
                stop_metrics=[],
                variants=[
                    VariantCreate(name="A", value="a", weight=50, is_control=True),
                    VariantCreate(name="B", value="b", weight=50, is_control=False),
                ],
            )

            with pytest.raises(ApiHTTPException) as exc:
                await experiment_service.create_experiment(data, "creator")
            assert exc.value.api_code == ErrorCode.BAD_REQUEST

    @pytest.mark.asyncio
    class TestUpdateExperiment:
        async def test_update_name_only(self, experiment_service):
            current_version = _make_version()
            exp = _make_experiment(current_version=current_version)
            experiment_service.get_experiment = AsyncMock(return_value=exp)
            experiment_service.experiment_repo.update = AsyncMock()

            data = ExperimentUpdate(name="Updated", traffic_percentage=None)
            await experiment_service.update_experiment(exp.id, exp.created_by_id, data)

            assert exp.name == "Updated"
            experiment_service.experiment_repo.update.assert_called_once()

        async def test_update_creates_new_version_with_stop_metrics(self, experiment_service):
            current_version = _make_version()
            exp = _make_experiment(current_version=current_version)
            exp.versions = [current_version]
            experiment_service.get_experiment = AsyncMock(return_value=exp)
            experiment_service.experiment_repo.update = AsyncMock()
            experiment_service._load_metrics_by_names = AsyncMock(
                return_value=[
                    Metric(
                        id="metric-stop",
                        name="stop-metric",
                        metric_type=MetricType.COUNT,
                        clickhouse_query_template="select 1",
                        higher_is_bad=False,
                    )
                ]
            )

            data = ExperimentUpdate(stop_metrics=["stop-metric"])
            await experiment_service.update_experiment(exp.id, exp.created_by_id, data)

            assert exp.current_version.version == 2
            assert len(exp.current_version.stop_metrics) == 1

        async def test_update_rejects_if_not_draft(self, experiment_service):
            current_version = _make_version(status=ExperimentStatus.ACTIVE)
            exp = _make_experiment(current_version=current_version)
            experiment_service.get_experiment = AsyncMock(return_value=exp)

            data = ExperimentUpdate(name="Updated")
            with pytest.raises(ApiHTTPException) as exc:
                await experiment_service.update_experiment(exp.id, exp.created_by_id, data)
            assert exc.value.api_code == ErrorCode.BAD_REQUEST

    @pytest.mark.asyncio
    class TestSubmitForReview:
        async def test_submit_success(self, experiment_service):
            current_version = _make_version()
            exp = _make_experiment(current_version=current_version)
            experiment_service.get_experiment = AsyncMock(return_value=exp)
            experiment_service.experiment_repo.update = AsyncMock()
            experiment_service.approval_service.request_approval = AsyncMock()

            await experiment_service.submit_for_review("exp_id", "creator")

            assert current_version.status == ExperimentStatus.PENDING_APPROVAL
            experiment_service.approval_service.request_approval.assert_called_once()

    @pytest.mark.asyncio
    class TestLaunchExperiment:
        async def test_launch_success(self, experiment_service):
            current_version = _make_version(status=ExperimentStatus.APPROVED)
            exp = _make_experiment(current_version=current_version)
            experiment_service.get_experiment = AsyncMock(return_value=exp)
            experiment_service.user_repo.get = AsyncMock(
                return_value=SimpleNamespace(id="creator", role=UserRole.EXPERIMENTER)
            )
            experiment_service.approval_service.check_approval_status = AsyncMock(
                return_value=(True, 1, 1)
            )
            experiment_service.experiment_repo.has_active_for_flag = AsyncMock(return_value=False)
            experiment_service.experiment_repo.update = AsyncMock()

            await experiment_service.launch_experiment("exp_id", "creator")
            assert current_version.status == ExperimentStatus.ACTIVE
            assert current_version.started_at is not None

    @pytest.mark.asyncio
    class TestFinishExperiment:
        async def test_finish_winner_requires_variant(self, experiment_service):
            current_version = _make_version(status=ExperimentStatus.ACTIVE)
            exp = _make_experiment(current_version=current_version)
            experiment_service.get_experiment = AsyncMock(return_value=exp)

            data = ExperimentFinish(
                resolution=ExperimentResolution.ROLLOUT_WINNER,
                winner_variant_id=None,
                finish_comment="done",
            )
            with pytest.raises(ApiHTTPException) as exc:
                await experiment_service.finish_experiment(exp.id, exp.created_by_id, data)
            assert exc.value.api_code == ErrorCode.BAD_REQUEST
