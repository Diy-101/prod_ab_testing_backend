import pytest
from httpx import AsyncClient

from app.models.user import User

pytestmark = pytest.mark.asyncio


async def test_users_api_list(test_client: AsyncClient, create_admin: User):
    """Тест получения списка пользователей."""
    resp = await test_client.get("/api/v1/users")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 1
    assert any(u["id"] == create_admin.id for u in data)


async def test_users_api_me(test_client: AsyncClient, create_admin: User):
    """Тест получения текущего пользователя."""
    resp = await test_client.get("/api/v1/users/me")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == create_admin.id
    assert data["email"] == create_admin.email
