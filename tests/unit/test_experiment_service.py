from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.experiment import Experiment
from app.schemas.experiment import (
    ExperimentCreate,
    ExperimentStatus,
    VariantCreate,
)
from app.services.experiment_service import ExperimentService


@pytest.fixture
def experiment_service():
    db = AsyncMock()
    with (
        patch("app.services.experiment_service.ExperimentRepository"),
        patch("app.services.experiment_service.FeatureFlagRepository"),
        patch("app.services.experiment_service.ApprovalService"),
    ):
        return ExperimentService(db)


class TestExperimentService:
    class TestTransitions:
        @pytest.mark.parametrize(
            "current_status, target_status, expected_success",
            [
                # Успешные переходы
                (ExperimentStatus.DRAFT, ExperimentStatus.PENDING_APPROVAL, True),
                (ExperimentStatus.APPROVED, ExperimentStatus.ACTIVE, True),
                (ExperimentStatus.ACTIVE, ExperimentStatus.FINISHED, True),
                # Недопустимые переходы
                (ExperimentStatus.DRAFT, ExperimentStatus.ACTIVE, False),
                (ExperimentStatus.ACTIVE, ExperimentStatus.DRAFT, False),
            ],
        )
        def test_transition(
            self, experiment_service, current_status, target_status, expected_success
        ):
            """Проверка логики разрешенных и запрещенных переходов статусов."""
            experiment = MagicMock(spec=Experiment, status=current_status)
            if expected_success:
                experiment_service._transition(experiment, target_status)
                assert experiment.status == target_status
            else:
                with pytest.raises(ApiHTTPException) as exc:
                    experiment_service._transition(experiment, target_status)
                assert exc.value.status_code == 409
                assert exc.value.api_code == ErrorCode.EXPERIMENT_INVALID_STATUS_TRANSITION

    @pytest.mark.asyncio
    class TestCreateExperiment:
        @pytest.mark.parametrize(
            "flag_exists, variants, expected_error",
            [
                # Успешное создание
                (
                    True,
                    [
                        VariantCreate(name="A", value="a", weight=50),
                        VariantCreate(name="B", value="b", weight=50),
                    ],
                    None,
                ),
                # Ошибка: Флаг не найден
                (
                    False,
                    [
                        VariantCreate(name="A", value="a", weight=50),
                        VariantCreate(name="B", value="b", weight=50),
                    ],
                    ErrorCode.FLAG_NOT_FOUND,
                ),
                # Ошибка: Сумма весов не равна 100
                (
                    True,
                    [
                        VariantCreate(name="A", value="a", weight=50),
                        VariantCreate(name="B", value="b", weight=60),
                    ],
                    ErrorCode.EXPERIMENT_WEIGHTS_INVALID,
                ),
            ],
        )
        async def test_create_experiment_cases(
            self, experiment_service, flag_exists, variants, expected_error
        ):
            """Проверка основных сценариев создания эксперимента."""
            flag_repo = experiment_service.flag_repo
            exp_repo = experiment_service.experiment_repo

            if flag_exists:
                mock_exp = MagicMock(name="Test API")
                mock_exp.name = "Test API"
                mock_exp.id = "1"
                mock_exp.status = ExperimentStatus.DRAFT
                mock_exp.variants = variants
                mock_exp.traffic_percentage = 100
                mock_exp.targeting_rules = {}
            else:
                mock_exp = None

            # Настройка моков
            flag_repo.get_by_key = AsyncMock(return_value=mock_exp)
            exp_repo.list_all = AsyncMock(return_value=[])  # Нет других активных экспериментов
            exp_repo.create = AsyncMock(side_effect=lambda e: e)
            exp_repo.get_by_id = AsyncMock(return_value=mock_exp)

            data = ExperimentCreate(
                name="Test API",
                flag_key="flag_1",
                traffic_percentage=100,
                targeting_rules={},
                variants=variants,
            )

            if expected_error:
                with pytest.raises(ApiHTTPException) as exc:
                    await experiment_service.create_experiment(data, "creator_id")
                assert exc.value.api_code == expected_error
            else:
                result = await experiment_service.create_experiment(data, "creator_id")
                assert result.name == "Test API"
                assert len(result.variants) == 2
                exp_repo.create.assert_called_once()

    @pytest.mark.asyncio
    class TestSubmitForReview:
        async def test_submit_success(self, experiment_service):
            """Успешная отправка на ревью меняет статус на PENDING_APPROVAL."""
            exp = MagicMock(spec=Experiment, status=ExperimentStatus.DRAFT, variants=[1, 2])
            experiment_service.get_experiment = AsyncMock(return_value=exp)
            experiment_service.experiment_repo.update = AsyncMock()
            experiment_service.approval_service.request_approval = AsyncMock()

            await experiment_service.submit_for_review("exp_id", "user_id")

            assert exp.status == ExperimentStatus.PENDING_APPROVAL
            experiment_service.approval_service.request_approval.assert_called_once()

    @pytest.mark.asyncio
    class TestLaunchExperiment:
        @pytest.mark.parametrize(
            "approvals_enough, expected_success, expected_code",
            [
                (True, True, None),  # Успешный запуск
                (False, False, ErrorCode.INSUFFICIENT_APPROVALS),  # Не хватает аппрувов
            ],
        )
        async def test_launch_cases(
            self, experiment_service, approvals_enough, expected_success, expected_code
        ):
            """Проверка запуска эксперимента: требуются одобрения и отсутствие других активных экспериментов."""
            exp = MagicMock(spec=Experiment, status=ExperimentStatus.APPROVED, flag_key="flag")
            experiment_service.get_experiment = AsyncMock(return_value=exp)

            # Мок сервиса аппрувов
            experiment_service.approval_service.check_approval_status = AsyncMock(
                return_value=(approvals_enough, 1, 2)
            )
            # Допустим, других активных экспериментов нет
            experiment_service.experiment_repo.has_active_for_flag = AsyncMock(return_value=False)
            experiment_service.experiment_repo.update = AsyncMock()

            if expected_success:
                await experiment_service.launch_experiment("exp_id", "user_id")
                assert exp.status == ExperimentStatus.ACTIVE
                assert exp.started_at is not None
            else:
                with pytest.raises(ApiHTTPException) as exc:
                    await experiment_service.launch_experiment("exp_id", "user_id")
                assert exc.value.api_code == expected_code
