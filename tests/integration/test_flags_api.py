"""Интеграционные тесты для эндпоинтов API /flags."""

import pytest
from fastapi.testclient import TestClient

from app.models.feature_flag import FeatureFlag

pytestmark = pytest.mark.integration


class TestCreateFlagAPI:
    """Тесты для эндпоинта POST /flags."""

    def test_create_flag_api(
        self,
        test_client: TestClient,
    ) -> None:
        """Проверка успешного создания флага через API."""
        flag_data = {
            "key": "new_feature",
            "default_value": "true",
            "description": "New feature flag",
        }

        response = test_client.post("/flags", json=flag_data)

        assert response.status_code == 201
        data = response.json()
        assert data["key"] == flag_data["key"]
        assert data["default_value"] == flag_data["default_value"]
        assert data["description"] == flag_data["description"]
        assert "id" in data
        assert "created_at" in data
        assert "updated_at" in data

    def test_create_flag_duplicate_key_api(
        self,
        test_client: TestClient,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка ошибки 400 для дублирующегося ключа."""
        flag_data = {
            "key": created_flag.key,
            "default_value": "false",
        }

        response = test_client.post("/flags", json=flag_data)

        assert response.status_code == 400
        data = response.json()
        assert data["code"] == "FLAG_KEY_ALREADY_EXISTS"

    def test_create_flag_invalid_key_format(
        self,
        test_client: TestClient,
    ) -> None:
        """Проверка ошибки валидации при неверном формате ключа."""
        flag_data = {
            "key": "Invalid-Key!",  # Недопустимые символы
            "default_value": "true",
        }

        response = test_client.post("/flags", json=flag_data)

        assert response.status_code == 422  # Ошибка валидации


class TestListFlagsAPI:
    """Тесты для эндпоинта GET /flags."""

    def test_list_flags_api(
        self,
        test_client: TestClient,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка получения списка всех флагов."""
        # Создаем еще один флаг
        another_flag = {
            "key": "another_feature",
            "default_value": "false",
        }
        test_client.post("/flags", json=another_flag)

        response = test_client.get("/flags")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 2
        assert any(f["key"] == created_flag.key for f in data)
        assert any(f["key"] == "another_feature" for f in data)

    def test_list_flags_empty(
        self,
        test_client: TestClient,
    ) -> None:
        """Проверка пустого списка, когда флаги отсутствуют."""
        response = test_client.get("/flags")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 0


class TestGetFlagAPI:
    """Тесты для эндпоинта GET /flags/{flag_id}."""

    def test_get_flag_api(
        self,
        test_client: TestClient,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка получения одного флага по ID."""
        response = test_client.get(f"/flags/{created_flag.id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == created_flag.id
        assert data["key"] == created_flag.key
        assert data["default_value"] == created_flag.default_value

    def test_get_flag_not_found_api(
        self,
        test_client: TestClient,
    ) -> None:
        """Проверка ошибки 404 для несуществующего флага."""
        response = test_client.get("/flags/non_existent_id")

        assert response.status_code == 404
        data = response.json()
        assert data["code"] == "FLAG_NOT_FOUND"


class TestUpdateFlagAPI:
    """Тесты для эндпоинта PATCH /flags/{flag_id}."""

    def test_update_flag_api(
        self,
        test_client: TestClient,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка успешного обновления флага."""
        update_data = {
            "default_value": "false",
            "description": "Updated via API",
        }

        response = test_client.patch(f"/flags/{created_flag.id}", json=update_data)

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == created_flag.id
        assert data["default_value"] == "false"
        assert data["description"] == "Updated via API"

    def test_update_flag_partial_api(
        self,
        test_client: TestClient,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка частичного обновления флага."""
        update_data = {"default_value": "false"}

        response = test_client.patch(f"/flags/{created_flag.id}", json=update_data)

        assert response.status_code == 200
        data = response.json()
        assert data["default_value"] == "false"
        assert data["description"] == created_flag.description

    def test_update_flag_not_found_api(
        self,
        test_client: TestClient,
    ) -> None:
        """Проверка ошибки 404 для несуществующего флага."""
        update_data = {"default_value": "false"}

        response = test_client.patch("/flags/non_existent_id", json=update_data)

        assert response.status_code == 404
        data = response.json()
        assert data["code"] == "FLAG_NOT_FOUND"


class TestDeleteFlagAPI:
    """Тесты для эндпоинта DELETE /flags/{flag_id}."""

    def test_delete_flag_api(
        self,
        test_client: TestClient,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка успешного удаления флага."""
        response = test_client.delete(f"/flags/{created_flag.id}")

        assert response.status_code == 204

        # Проверяем, что флаг удален
        get_response = test_client.get(f"/flags/{created_flag.id}")
        assert get_response.status_code == 404

    def test_delete_flag_not_found_api(
        self,
        test_client: TestClient,
    ) -> None:
        """Проверка ошибки 404 для несуществующего флага."""
        response = test_client.delete("/flags/non_existent_id")

        assert response.status_code == 404
        data = response.json()
        assert data["code"] == "FLAG_NOT_FOUND"
