import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.approver_group import ApproverGroup
from app.models.user import User, UserRole

pytestmark = pytest.mark.integration


@pytest.fixture
async def create_another_experimenter(async_db_session: AsyncSession) -> User:
    """Создает еще одного пользователя-экспериментатора для тестов создания групп."""
    user = User(
        email="another_exp@test.com",
        hashed_password="hashed_password",
        role=UserRole.EXPERIMENTER,
    )
    async_db_session.add(user)
    await async_db_session.commit()
    await async_db_session.refresh(user)
    return user


class TestApproverGroupsAPI:
    """Тесты для эндпоинтов API /approver-groups."""

    async def test_create_approver_group(
        self,
        test_client: AsyncClient,
        create_another_experimenter: User,
        create_admin: User,
    ) -> None:
        """Проверка успешного создания группы аппруверов."""
        group_data = {
            "experimenter_id": create_another_experimenter.id,
            "approver_ids": [create_admin.id],
            "min_approvals_required": 1,
        }

        response = await test_client.post("/api/v1/approver-groups", json=group_data)

        assert response.status_code == 200
        data = response.json()
        assert data["experimenter_id"] == group_data["experimenter_id"]
        assert data["min_approvals_required"] == group_data["min_approvals_required"]
        assert "id" in data

    async def test_create_duplicate_approver_group(
        self,
        test_client: AsyncClient,
        create_approver_group: ApproverGroup,
    ) -> None:
        """Проверка ошибки 400 при дублировании группы для экспериментатора."""
        group_data = {
            "experimenter_id": create_approver_group.experimenter_id,
            "approver_ids": [],
            "min_approvals_required": 1,
        }

        response = await test_client.post("/api/v1/approver-groups", json=group_data)

        assert response.status_code == 400
        data = response.json()
        print(data)
        assert data["code"] == "APPROVER_GROUP_ALREADY_EXISTS"

    async def test_get_approver_group(
        self,
        test_client: AsyncClient,
        create_approver_group: ApproverGroup,
    ) -> None:
        """Проверка получения группы аппруверов по ID экспериментатора."""
        response = await test_client.get(
            f"/api/v1/approver-groups/{create_approver_group.experimenter_id}"
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == create_approver_group.id
        assert data["experimenter_id"] == create_approver_group.experimenter_id

    async def test_get_non_existent_approver_group(
        self,
        test_client: AsyncClient,
    ) -> None:
        """Проверка ошибки 404 для несуществующей группы."""
        response = await test_client.get("/api/v1/approver-groups/non_existent_experimenter")

        assert response.status_code == 404
        data = response.json()
        assert data["code"] == "USER_NOT_FOUND"

    async def test_update_approver_group(
        self,
        test_client: AsyncClient,
        create_approver_group: ApproverGroup,
    ) -> None:
        """Проверка успешного обновления группы аппруверов."""
        update_data = {
            "min_approvals_required": 1,
        }

        response = await test_client.patch(
            f"/api/v1/approver-groups/{create_approver_group.id}", json=update_data
        )

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == create_approver_group.id
        assert data["min_approvals_required"] == 1

    async def test_update_non_existent_approver_group(
        self,
        test_client: AsyncClient,
    ) -> None:
        """Проверка ошибки 404 при обновлении несуществующей группы."""
        update_data = {
            "min_approvals_required": 2,
        }

        response = await test_client.patch(
            "/api/v1/approver-groups/non_existent_group", json=update_data
        )

        assert response.status_code == 404
        data = response.json()
        assert data["code"] == "APPROVER_GROUP_NOT_FOUND"
