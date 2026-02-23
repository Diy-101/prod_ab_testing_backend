from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.exceptions import ApiHTTPException
from app.models.approval import Approval, ApprovalStatus
from app.models.experiment import Experiment, ExperimentStatus


class TestApprovalService:

    @pytest.mark.asyncio
    async def test_get_eligible_approvers_success(self, approval_service):
        """Проверка успешного получения аппруверов (Критерий B3-5)."""
        mock_group = MagicMock()
        mock_group.approvers = [MagicMock(id="appr_1"), MagicMock(id="appr_2")]
        mock_group.min_approvals_required = 1
        approval_service.approver_group_repo.get_by_experimenter_id = AsyncMock(
            return_value=mock_group
        )

        approvers, min_req = await approval_service.get_eligible_approvers("exp_1")

        assert approvers == ["appr_1", "appr_2"]
        assert min_req == 1
        approval_service.approver_group_repo.get_by_experimenter_id.assert_called_once_with("exp_1")

    @pytest.mark.asyncio
    async def test_get_eligible_approvers_not_found_negative(self, approval_service):
        """Негативный тест: нет доступных аппруверов (Критерий B8-1)."""
        approval_service.approver_group_repo.get_by_experimenter_id = AsyncMock(return_value=None)
        approval_service.user_repo.get_admins = AsyncMock(return_value=[])

        with pytest.raises(ApiHTTPException) as exc_info:
            await approval_service.get_eligible_approvers("exp_1")

        assert exc_info.value.status_code == 404
        assert exc_info.value.api_code == "APPROVAL_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_request_approval_success(self, approval_service):
        """Создание запросов на ревью: переход draft -> in_review (Критерий B3-1)."""
        approval_service.get_eligible_approvers = AsyncMock(return_value=(["appr_1"], 1))
        approval_service.approval_repo.get_by_experiment_and_approver = AsyncMock(return_value=None)

        created_mock = Approval(
            experiment_id="exp_id", approver_id="appr_1", status=ApprovalStatus.PENDING
        )
        approval_service.approval_repo.create = AsyncMock(return_value=created_mock)

        result = await approval_service.request_approval("exp_id", "user_1")

        assert len(result) == 1
        assert result[0].status == ApprovalStatus.PENDING
        approval_service.approval_repo.create.assert_called_once()

    @pytest.mark.asyncio
    async def test_approve_experiment_state_transition(self, approval_service):
        """Проверка одобрения и перехода эксперимента в APPROVED (Критерии B3-2 и B3-3)."""
        mock_approval = Approval(
            experiment_id="exp_id", approver_id="appr_1", status=ApprovalStatus.PENDING
        )
        approval_service.approval_repo.get_by_experiment_and_approver = AsyncMock(
            return_value=mock_approval
        )
        approval_service.approval_repo.update = AsyncMock(return_value=mock_approval)

        mock_experiment = MagicMock(spec=Experiment)
        mock_experiment.id = "exp_id"
        mock_experiment.created_by_id = "user_1"
        mock_experiment.current_version = MagicMock(status=ExperimentStatus.PENDING_APPROVAL)
        approval_service.experiment_repo.get_by_id = AsyncMock(return_value=mock_experiment)

        approval_service.approval_repo.count_approvals = AsyncMock(return_value=2)
        approval_service.get_eligible_approvers = AsyncMock(return_value=(["appr_1", "appr_2"], 2))
        approval_service.experiment_repo.update = AsyncMock()

        result = await approval_service.approve_experiment("exp_id", "appr_1")

        assert result.status == ApprovalStatus.APPROVED
        assert mock_experiment.current_version.status == ExperimentStatus.APPROVED
        approval_service.experiment_repo.update.assert_called_once_with(mock_experiment)

    @pytest.mark.asyncio
    async def test_approve_invalid_transition_negative(self, approval_service):
        """Негативный тест: блокировка двойного аппрува"""
        mock_approval = Approval(
            experiment_id="exp_id", approver_id="appr_1", status=ApprovalStatus.APPROVED
        )
        approval_service.approval_repo.get_by_experiment_and_approver = AsyncMock(
            return_value=mock_approval
        )

        with pytest.raises(ApiHTTPException) as exc_info:
            await approval_service.approve_experiment("exp_id", "appr_1")

        assert exc_info.value.status_code == 400
        assert (
            getattr(exc_info.value, "code", getattr(exc_info.value, "api_code", ""))
            == "APPROVAL_ALREADY_EXISTS"
        )
