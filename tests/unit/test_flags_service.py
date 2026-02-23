"""Юнит-тесты для FeatureFlagService."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.feature_flag import FeatureFlag
from app.schemas.feature_flag import FeatureFlagCreate, FeatureFlagUpdate
from app.services.flags_service import FeatureFlagService

pytestmark = pytest.mark.unit


class TestCreateFlag:
    """Тесты для метода create_flag."""

    async def test_create_flag_success(
        self,
        async_db_session: AsyncSession,
        sample_flag_data: FeatureFlagCreate,
    ) -> None:
        """Проверка успешного создания флага."""
        service = FeatureFlagService(async_db_session)

        flag = await service.create_flag(sample_flag_data)

        assert flag.id is not None
        assert flag.key == sample_flag_data.key
        assert flag.default_value == sample_flag_data.default_value
        assert flag.description == sample_flag_data.description
        assert flag.created_at is not None
        assert flag.updated_at is not None

    async def test_create_flag_duplicate_key(
        self,
        async_db_session: AsyncSession,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка ошибки при создании флага с существующим ключом."""
        service = FeatureFlagService(async_db_session)

        duplicate_data = FeatureFlagCreate(
            key=created_flag.key,
            value_type="string",
            default_value="false",
        )

        with pytest.raises(ApiHTTPException) as exc_info:
            await service.create_flag(duplicate_data)

        assert exc_info.value.status_code == 400
        assert exc_info.value.api_code == ErrorCode.FLAG_KEY_ALREADY_EXISTS


class TestGetFlag:
    """Тесты для метода get_flag."""

    async def test_get_flag_success(
        self,
        async_db_session: AsyncSession,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка получения флага по ID."""
        service = FeatureFlagService(async_db_session)

        flag = await service.get_flag(created_flag.id)

        assert flag.id == created_flag.id
        assert flag.key == created_flag.key
        assert flag.default_value == created_flag.default_value

    async def test_get_flag_not_found(
        self,
        async_db_session: AsyncSession,
    ) -> None:
        """Проверка ошибки 404 для несуществующего ID."""
        service = FeatureFlagService(async_db_session)

        with pytest.raises(ApiHTTPException) as exc_info:
            await service.get_flag("non_existent_id")

        assert exc_info.value.status_code == 404
        assert exc_info.value.api_code == ErrorCode.FLAG_NOT_FOUND


class TestGetFlagByKey:
    """Тесты для метода get_flag_by_key."""

    async def test_get_flag_by_key_success(
        self,
        async_db_session: AsyncSession,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка получения флага по ключу."""
        service = FeatureFlagService(async_db_session)

        flag = await service.get_flag_by_key(created_flag.key)

        assert flag.id == created_flag.id
        assert flag.key == created_flag.key
        assert flag.default_value == created_flag.default_value

    async def test_get_flag_by_key_not_found(
        self,
        async_db_session: AsyncSession,
    ) -> None:
        """Проверка ошибки 404 для несуществующего ключа."""
        service = FeatureFlagService(async_db_session)

        with pytest.raises(ApiHTTPException) as exc_info:
            await service.get_flag_by_key("non_existent_key")

        assert exc_info.value.status_code == 404
        assert exc_info.value.api_code == ErrorCode.FLAG_NOT_FOUND


class TestListFlags:
    """Тесты для метода list_flags."""

    async def test_list_flags(
        self,
        async_db_session: AsyncSession,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка получения списка всех флагов."""
        service = FeatureFlagService(async_db_session)

        # Создаем дополнительный флаг
        another_flag_data = FeatureFlagCreate(
            key="another_feature",
            value_type="string",
            default_value="false",
        )
        await service.create_flag(another_flag_data)

        flags = await service.list_flags()

        assert len(flags) == 2
        assert any(f.key == created_flag.key for f in flags)
        assert any(f.key == "another_feature" for f in flags)

    async def test_list_flags_empty(
        self,
        async_db_session: AsyncSession,
    ) -> None:
        """Проверка получения списка флагов, когда их нет."""
        service = FeatureFlagService(async_db_session)

        flags = await service.list_flags()

        assert len(flags) == 0


class TestUpdateFlag:
    """Тесты для метода update_flag."""

    async def test_update_flag_success(
        self,
        async_db_session: AsyncSession,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка успешного обновления флага."""
        service = FeatureFlagService(async_db_session)

        update_data = FeatureFlagUpdate(
            default_value="false",
        )

        updated_flag = await service.update_flag(created_flag.id, update_data)

        assert updated_flag.id == created_flag.id
        assert updated_flag.key == created_flag.key
        assert updated_flag.default_value == "false"
        assert updated_flag.description == created_flag.description

    async def test_update_flag_partial(
        self,
        async_db_session: AsyncSession,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка частичного обновления флага."""
        service = FeatureFlagService(async_db_session)

        update_data = FeatureFlagUpdate(default_value="false")

        updated_flag = await service.update_flag(created_flag.id, update_data)

        assert updated_flag.default_value == "false"
        assert updated_flag.description == created_flag.description

    async def test_update_flag_not_found(
        self,
        async_db_session: AsyncSession,
    ) -> None:
        """Проверка ошибки 404 при обновлении несуществующего флага."""
        service = FeatureFlagService(async_db_session)

        update_data = FeatureFlagUpdate(default_value="false")

        with pytest.raises(ApiHTTPException) as exc_info:
            await service.update_flag("non_existent_id", update_data)

        assert exc_info.value.status_code == 404
        assert exc_info.value.api_code == ErrorCode.FLAG_NOT_FOUND


class TestDeleteFlag:
    """Тесты для метода delete_flag."""

    async def test_delete_flag_success(
        self,
        async_db_session: AsyncSession,
        created_flag: FeatureFlag,
    ) -> None:
        """Проверка успешного удаления флага."""
        service = FeatureFlagService(async_db_session)

        result = await service.delete_flag(created_flag.id)

        assert result is True

        # Проверяем, что флаг удален
        with pytest.raises(ApiHTTPException):
            await service.get_flag(created_flag.id)

    async def test_delete_flag_not_found(
        self,
        async_db_session: AsyncSession,
    ) -> None:
        """Проверка ошибки 404 при удалении несуществующего флага."""
        service = FeatureFlagService(async_db_session)

        with pytest.raises(ApiHTTPException) as exc_info:
            await service.delete_flag("non_existent_id")

        assert exc_info.value.status_code == 404
        assert exc_info.value.api_code == ErrorCode.FLAG_NOT_FOUND
