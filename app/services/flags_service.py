"""Сервис для управления feature flags."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.feature_flag import FeatureFlag, FlagValueType
from app.repositories.feature_flag import FeatureFlagRepository
from app.schemas.feature_flag import FeatureFlagCreate, FeatureFlagUpdate


class FeatureFlagService:
    """Сервис для бизнес-логики feature flags."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.flag_repo = FeatureFlagRepository(db)

    async def create_flag(self, flag_data: FeatureFlagCreate) -> FeatureFlag:
        """Создать новый feature flag.

        Args:
            flag_data: Данные для создания флага

        Returns:
            FeatureFlag: Созданный флаг

        Raises:
            ApiHTTPException: Если флаг с таким ключом уже существует
        """
        # Проверка на существование
        existing = await self.flag_repo.get_by_key(flag_data.key)
        if existing:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.FLAG_KEY_ALREADY_EXISTS,
                message=f"Флаг с ключом '{flag_data.key}' уже существует",
            )

        # Создание флага
        from uuid import uuid4

        flag = FeatureFlag(
            id=str(uuid4()),
            key=flag_data.key,
            value_type=flag_data.value_type,
            default_value=flag_data.default_value,
            description=flag_data.description,
        )

        return await self.flag_repo.create(flag)

    async def get_flag(self, flag_id: str) -> FeatureFlag:
        """Получить флаг по ID.

        Args:
            flag_id: ID флага

        Returns:
            FeatureFlag: Найденный флаг

        Raises:
            ApiHTTPException: Если флаг не найден
        """
        flag = await self.flag_repo.get(flag_id)
        if not flag:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.FLAG_NOT_FOUND,
                message=f"Флаг с ID {flag_id} не найден",
            )
        return flag

    async def get_flag_by_key(self, key: str) -> FeatureFlag:
        """Получить флаг по ключу.

        Args:
            key: Ключ флага

        Returns:
            FeatureFlag: Найденный флаг

        Raises:
            ApiHTTPException: Если флаг не найден
        """
        flag = await self.flag_repo.get_by_key(key)
        if not flag:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.FLAG_NOT_FOUND,
                message=f"Флаг с ключом '{key}' не найден",
            )
        return flag

    async def list_flags(self) -> list[FeatureFlag]:
        """Получить список всех флагов.

        Returns:
            list[FeatureFlag]: Список флагов
        """
        return await self.flag_repo.get_all()

    async def update_flag(self, flag_id: str, flag_data: FeatureFlagUpdate) -> FeatureFlag:
        """Обновить флаг.

        Args:
            flag_id: ID флага
            flag_data: Данные для обновления

        Returns:
            FeatureFlag: Обновленный флаг

        Raises:
            ApiHTTPException: Если флаг не найден
        """
        flag = await self.get_flag(flag_id)

        # Обновление полей
        if flag_data.default_value is not None:
            # Проверяем соответствие типа значения типу флага
            if not self._matches_value_type(flag_data.default_value, flag.value_type):
                raise ApiHTTPException(
                    status_code=400,
                    code=ErrorCode.BAD_REQUEST,
                    message="default_value не соответствует типу флага",
                )
            flag.default_value = flag_data.default_value

        return await self.flag_repo.update(flag)

    @staticmethod
    def _matches_value_type(value: str | int | float | bool, value_type: FlagValueType) -> bool:
        if value_type == FlagValueType.STRING:
            return isinstance(value, str)
        if value_type == FlagValueType.BOOL:
            return isinstance(value, bool)
        if value_type == FlagValueType.NUMBER:
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        return False

    async def delete_flag(self, flag_id: str) -> bool:
        """Удалить флаг.

        Args:
            flag_id: ID флага

        Returns:
            bool: True если удален

        Raises:
            ApiHTTPException: Если флаг не найден
        """
        flag = await self.get_flag(flag_id)
        deleted = await self.flag_repo.delete(flag.id)

        if not deleted:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.FLAG_NOT_FOUND,
                message=f"Не удалось удалить флаг с ID {flag_id}",
            )

        return deleted
