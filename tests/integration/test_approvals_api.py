import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.approval import Approval, ApprovalStatus

pytestmark = pytest.mark.integration


class TestApprovalsAPI:
    """Тесты для эндпоинтов API /approvals."""

    async def test_get_pending_approvals(
        self,
        test_client: AsyncClient,
        create_pending_approval: Approval,
    ) -> None:
        """Проверка получения списка ожидающих одобрений."""
        response = await test_client.get("/api/v1/approvals/pending")

        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1
        # Убедимся, что наше одобрение есть в списке
        approval_ids = [item["id"] for item in data]
        assert create_pending_approval.id in approval_ids

        # Проверяем конкретный объект
        target_approval = next(item for item in data if item["id"] == create_pending_approval.id)
        assert target_approval["experiment_id"] == create_pending_approval.experiment_id
        assert target_approval["approver_id"] == create_pending_approval.approver_id
        assert target_approval["status"] == ApprovalStatus.PENDING.value

    async def test_approve_experiment(
        self,
        test_client: AsyncClient,
        create_pending_approval: Approval,
        async_db_session: AsyncSession,
    ) -> None:
        """Проверка успешного одобрения эксперимента."""
        action_data = {"comment": "LGTM!"}

        response = await test_client.post(
            f"/api/v1/approvals/{create_pending_approval.experiment_id}/approve", json=action_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == ApprovalStatus.APPROVED.value
        assert data["comment"] == action_data["comment"]

        # Убедимся, что статус в БД обновился
        await async_db_session.refresh(create_pending_approval)
        assert create_pending_approval.status == ApprovalStatus.APPROVED

    async def test_reject_experiment(
        self,
        test_client: AsyncClient,
        create_pending_approval: Approval,
        async_db_session: AsyncSession,
    ) -> None:
        """Проверка успешного отклонения эксперимента."""
        action_data = {"comment": "Needs rework"}

        response = await test_client.post(
            f"/api/v1/approvals/{create_pending_approval.experiment_id}/reject", json=action_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == ApprovalStatus.REJECTED.value
        assert data["comment"] == action_data["comment"]

        # Убедимся, что статус в БД обновился
        await async_db_session.refresh(create_pending_approval)
        assert create_pending_approval.status == ApprovalStatus.REJECTED

    async def test_approve_already_processed_experiment(
        self,
        test_client: AsyncClient,
        create_pending_approval: Approval,
    ) -> None:
        """Проверка ошибки 400 при повторном одобрении."""
        action_data = {"comment": "First approval"}

        # Первое одобрение
        await test_client.post(
            f"/api/v1/approvals/{create_pending_approval.experiment_id}/approve", json=action_data
        )

        # Второе одобрение должно выдать 400
        response = await test_client.post(
            f"/api/v1/approvals/{create_pending_approval.experiment_id}/approve", json=action_data
        )

        assert response.status_code == 400
        data = response.json()
        assert data["code"] == "APPROVAL_ALREADY_EXISTS"

    async def test_approve_non_existent_experiment(
        self,
        test_client: AsyncClient,
    ) -> None:
        """Проверка ошибки 404 при одобрении несуществующего эксперимента."""
        action_data = {"comment": "Approving ghost"}

        response = await test_client.post(
            "/api/v1/approvals/non_existent_id/approve", json=action_data
        )

        assert response.status_code == 404
        data = response.json()
        assert data["code"] == "APPROVAL_NOT_FOUND"
