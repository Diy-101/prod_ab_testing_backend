import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models import UserRole
from app.models.experiment import Experiment, ExperimentHistory, Variant
from app.repositories.experiment import ExperimentRepository
from app.repositories.feature_flag import FeatureFlagRepository
from app.repositories.user import UserRepository
from app.schemas.experiment import (
    ExperimentCreate,
    ExperimentFinish,
    ExperimentStatus,
    ExperimentUpdate,
)
from app.services.approval_service import ApprovalService

ALLOWED_TRANSITIONS = {
    ExperimentStatus.DRAFT: {ExperimentStatus.PENDING_APPROVAL},
    ExperimentStatus.PENDING_APPROVAL: {ExperimentStatus.APPROVED, ExperimentStatus.REJECTED},
    ExperimentStatus.APPROVED: {ExperimentStatus.ACTIVE},
    ExperimentStatus.ACTIVE: {ExperimentStatus.PAUSED, ExperimentStatus.FINISHED},
    ExperimentStatus.PAUSED: {ExperimentStatus.ACTIVE, ExperimentStatus.FINISHED},
    ExperimentStatus.FINISHED: {ExperimentStatus.ARCHIVED},
    ExperimentStatus.REJECTED: {ExperimentStatus.ARCHIVED},
    ExperimentStatus.ARCHIVED: set(),
}


class ExperimentService:
    """Сервис для управления жизненным циклом экспериментов."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.experiment_repo = ExperimentRepository(db)
        self.flag_repo = FeatureFlagRepository(db)
        self.approval_service = ApprovalService(db)
        self.user_repo = UserRepository(db)

    def _transition(self, experiment: Experiment, target_status: ExperimentStatus) -> None:
        """Проверить и выполнить переход статуса эксперимента.

        Args:
            experiment: Экземпляр эксперимента
            target_status: Целевой статус для перехода

        Raises:
            ApiHTTPException: Если переход недопустим
        """
        allowed = ALLOWED_TRANSITIONS.get(experiment.status, set())
        if target_status not in allowed:
            raise ApiHTTPException(
                status_code=409,
                code=ErrorCode.EXPERIMENT_INVALID_STATUS_TRANSITION,
                message=f"Недопустимый переход статуса: {experiment.status} -> {target_status}",
            )
        experiment.status = target_status

    async def create_experiment(self, data: ExperimentCreate, creator_id: str) -> Experiment:
        """Создать новый эксперимент.

        Args:
            data: Данные для создания эксперимента
            creator_id: ID пользователя, создающего эксперимент

        Returns:
            Experiment: Созданный эксперимент

        Raises:
            ApiHTTPException: При ошибках валидации, отсутствии флага или дублировании имен вариантов
        """

        user = await self.user_repo.get(creator_id)
        if not user:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.USER_NOT_FOUND,
                message="Пользователь не найден",
            )

        if user.role != UserRole.EXPERIMENTER:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.PERMISSION_DENIED,
                message="У вас нет прав на создание эксперимента",
            )

        # 1. Проверить существование флага и отсутствие других активных/черновых экспериментов
        flag = await self.flag_repo.get_by_key(data.flag_key)
        if not flag:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.FLAG_NOT_FOUND,
                message=f"Feature flag '{data.flag_key}' не найден",
            )

        existing_experiments = await self.experiment_repo.list_all(flag_key=data.flag_key)
        for exp in existing_experiments:
            if exp.status not in (ExperimentStatus.FINISHED, ExperimentStatus.REJECTED):
                raise ApiHTTPException(
                    status_code=409,
                    code=ErrorCode.BAD_REQUEST,
                    message=f"Для флага '{data.flag_key}' уже существует эксперимент в статусе {exp.status}",
                )

        # 2. Проверить уникальность имен вариантов
        variant_names = [v.name for v in data.variants]
        if len(variant_names) != len(set(variant_names)):
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.VARIANT_NAME_DUPLICATE,
                message="Имена вариантов должны быть уникальными",
            )

        # 3. Проверить сумму весов
        total_weight = sum(v.weight for v in data.variants)
        if total_weight != 100:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.EXPERIMENT_WEIGHTS_INVALID,
                message=f"Сумма весов вариантов должна быть 100, получено {total_weight}",
            )

        # 4. Проверить, что есть хотя бы один вариант
        if not data.variants:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.EXPERIMENT_NO_VARIANTS,
                message="Эксперимент должен содержать варианты",
            )

        # 4.1 Проверить ровно один контрольный вариант
        control_count = sum(1 for v in data.variants if v.is_control)
        if control_count != 1:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="Эксперимент должен содержать ровно один контрольный вариант (is_control=True)",
            )

        # 5. Создать эксперимент
        experiment = Experiment(
            id=str(uuid.uuid4()),
            name=data.name,
            version=1,
            flag_key=data.flag_key,
            traffic_percentage=data.traffic_percentage,
            targeting_rules=data.targeting_rules,
            target_metrics=data.target_metrics,
            auxiliary_metrics=data.auxiliary_metrics,
            salt=uuid.uuid4().hex,
            created_by_id=creator_id,
        )

        # 6. Создать варианты
        variants = [
            Variant(
                id=str(uuid.uuid4()),
                experiment_id=experiment.id,
                name=v.name,
                value=v.value,
                weight=v.weight,
                is_control=v.is_control,
            )
            for v in data.variants
        ]
        experiment.variants = variants

        # Сохраняем в транзакции
        await self.experiment_repo.create(experiment)

        # 7. Сохранить историю
        config = {
            "name": experiment.name,
            "traffic_percentage": experiment.traffic_percentage,
            "targeting_rules": experiment.targeting_rules,
            "target_metrics": experiment.target_metrics,
            "auxiliary_metrics": experiment.auxiliary_metrics,
            "variants": [
                {"name": v.name, "value": v.value, "weight": v.weight, "is_control": v.is_control}
                for v in data.variants
            ],
        }
        history = ExperimentHistory(
            experiment_id=experiment.id,
            version=experiment.version,
            config=config,
        )
        self.db.add(history)
        await self.db.commit()

        return await self.get_experiment(experiment.id)

    async def get_experiment(self, experiment_id: str) -> Experiment:
        """Получить эксперимент по ID.

        Args:
            experiment_id: ID эксперимента

        Returns:
            Experiment: Экземпляр эксперимента

        Raises:
            ApiHTTPException: Если эксперимент не найден
        """
        experiment = await self.experiment_repo.get_by_id(experiment_id)
        if not experiment:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.EXPERIMENT_NOT_FOUND,
                message=f"Эксперимент '{experiment_id}' не найден",
            )
        return experiment

    async def list_experiments(self, flag_key: str | None = None) -> list[Experiment]:
        """Получить список экспериментов.

        Args:
            flag_key: Опциональный фильтр по ключу флага

        Returns:
            list[Experiment]: Список экспериментов
        """
        return await self.experiment_repo.list_all(flag_key=flag_key)

    async def update_experiment(
        self, experiment_id: str, user_id: str, data: ExperimentUpdate
    ) -> Experiment:
        """Обновить эксперимент. Допустимо только в статусе DRAFT.

        Args:
            experiment_id: ID эксперимента
            user_id: ID пользователя, обновляющего эксперимент
            data: Данные для обновления

        Returns:
            Experiment: Обновленный эксперимент

        Raises:
            ApiHTTPException: Если эксперимент не в статусе DRAFT
        """
        experiment = await self.get_experiment(experiment_id)

        if experiment.status != ExperimentStatus.DRAFT:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="Обновлять можно только эксперименты в статусе DRAFT",
            )

        if experiment.created_by_id != user_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на обновление этого эксперимента",
            )

        updated = False
        if data.name is not None:
            experiment.name = data.name
            updated = True
        if data.traffic_percentage is not None:
            experiment.traffic_percentage = data.traffic_percentage
            updated = True
        if data.targeting_rules is not None:
            experiment.targeting_rules = data.targeting_rules
            updated = True
        if data.target_metrics is not None:
            experiment.target_metrics = data.target_metrics
            updated = True
        if data.auxiliary_metrics is not None:
            experiment.auxiliary_metrics = data.auxiliary_metrics
            updated = True

        if updated:
            experiment.version += 1
            experiment = await self.experiment_repo.update(experiment)

            config = {
                "name": experiment.name,
                "traffic_percentage": experiment.traffic_percentage,
                "targeting_rules": experiment.targeting_rules,
                "target_metrics": experiment.target_metrics,
                "auxiliary_metrics": experiment.auxiliary_metrics,
            }
            history = ExperimentHistory(
                experiment_id=experiment.id,
                version=experiment.version,
                config=config,
            )
            self.db.add(history)
            await self.db.commit()

        return await self.get_experiment(experiment.id)

    async def submit_for_review(self, experiment_id: str, experimenter_id: str) -> None:
        """Отправить эксперимент на ревью (из DRAFT в PENDING_APPROVAL).

        Args:
            experiment_id: ID эксперимента
            experimenter_id: ID пользователя, запрашивающего ревью

        Raises:
            ApiHTTPException: Если у эксперимента меньше двух вариантов
        """
        experiment = await self.get_experiment(experiment_id)

        # Проверяем, что есть минимум 2 варианта для эксперимента (A/B тест минимум 2 группы)
        if len(experiment.variants) < 2:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="Для запуска ревью эксперимент должен содержать минимум 2 варианта",
            )

        # 1.2 Проверяем права пользователя на отправку на ревью
        if experiment.created_by_id != experimenter_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на отправку этого эксперимента на ревью",
            )

        self._transition(experiment, ExperimentStatus.PENDING_APPROVAL)
        await self.experiment_repo.update(experiment)

        try:
            # Создаем запросы на аппрув
            await self.approval_service.request_approval(experiment_id, experimenter_id)
        except ApiHTTPException:
            # Откат статуса если не удалось создать запросы
            experiment.status = ExperimentStatus.DRAFT
            await self.experiment_repo.update(experiment)
            raise

    async def launch_experiment(self, experiment_id: str, user_id: str) -> None:
        """Запустить эксперимент (перевод из APPROVED в ACTIVE).

        Args:
            experiment_id: ID эксперимента
            user_id: ID пользователя, запускающего эксперимент
        Raises:
            ApiHTTPException: Если недостаточно одобрений или уже есть активный эксперимент
        """

        # 1. Проверяем наличие эксперимент
        experiment = await self.get_experiment(experiment_id)
        if experiment is None:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.EXPERIMENT_NOT_FOUND,
                message=f"Эксперимент '{experiment_id}' не найден",
            )

        # 1.1 Проверяем наличие пользователя
        user = await self.user_repo.get(user_id)
        if user is None:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.USER_NOT_FOUND,
                message=f"Пользователь '{user_id}' не найден",
            )

        # 1.2 Проверяем статус эксперимента
        if experiment.status != ExperimentStatus.APPROVED:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="Эксперимент должен быть в статусе APPROVED для запуска",
            )

        # 1.3 Проверяем права пользователя на запуск
        if experiment.created_by_id != user_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на запуск этого эксперимента",
            )

        # 2. Проверяем достаточно ли аппрувов
        is_enough, current, required = await self.approval_service.check_approval_status(
            experiment_id, experiment.created_by_id
        )
        if not is_enough:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.INSUFFICIENT_APPROVALS,
                message=f"Недостаточно одобрений для запуска ({current}/{required})",
            )

        # 3. Проверяем нет ли уже активного эксперимента для этого флага
        if await self.experiment_repo.has_active_for_flag(
            experiment.flag_key, exclude_id=experiment.id
        ):
            raise ApiHTTPException(
                status_code=409,
                code=ErrorCode.BAD_REQUEST,
                message=f"Для флага '{experiment.flag_key}' уже есть активный эксперимент",
            )

        self._transition(experiment, ExperimentStatus.ACTIVE)
        experiment.started_at = datetime.utcnow()
        await self.experiment_repo.update(experiment)

    async def pause_experiment(self, experiment_id: str, user_id: str) -> None:
        """Приостановить эксперимент (перевод из ACTIVE в PAUSED).

        Args:
            experiment_id: ID эксперимента
            user_id: ID пользователя, приостанавливающего эксперимент
        """

        experiment = await self.get_experiment(experiment_id)

        if experiment.created_by_id != user_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на приостановку этого эксперимента",
            )

        self._transition(experiment, ExperimentStatus.PAUSED)
        await self.experiment_repo.update(experiment)

    async def resume_experiment(self, experiment_id: str, user_id: str) -> None:
        """Возобновить эксперимент (перевод из PAUSED в ACTIVE).

        Args:
            experiment_id: ID эксперимента
            user_id: ID пользователя, возобновляющего эксперимент

        Raises:
            ApiHTTPException: Если уже есть другой активный эксперимент для этого флага
        """
        experiment = await self.get_experiment(experiment_id)

        if experiment.created_by_id != user_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на возобновление этого эксперимента",
            )

        # Проверяем нет ли уже активного эксперимента для этого флага
        if await self.experiment_repo.has_active_for_flag(
            experiment.flag_key, exclude_id=experiment.id
        ):
            raise ApiHTTPException(
                status_code=409,
                code=ErrorCode.BAD_REQUEST,
                message=f"Для флага '{experiment.flag_key}' уже есть активный эксперимент",
            )

        self._transition(experiment, ExperimentStatus.ACTIVE)
        await self.experiment_repo.update(experiment)

    async def finish_experiment(
        self, experiment_id: str, user_id: str, finish_data: ExperimentFinish
    ) -> None:
        """Завершить эксперимент (перевод из ACTIVE/PAUSED в FINISHED).

        Args:
            experiment_id: ID эксперимента
            user_id: ID пользователя, завершающего эксперимент
            finish_data: Данные о завершении (резолюция, победитель, комментарий)
        """
        experiment = await self.get_experiment(experiment_id)

        if experiment.created_by_id != user_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на завершение этого эксперимента",
            )

        self._transition(experiment, ExperimentStatus.FINISHED)
        experiment.finished_at = datetime.utcnow()
        experiment.resolution = finish_data.resolution
        experiment.winner_variant_id = finish_data.winner_variant_id
        experiment.finish_comment = finish_data.finish_comment
        await self.experiment_repo.update(experiment)

    async def archive_experiment(self, experiment_id: str, user_id: str) -> None:
        """Архивировать эксперимент (перевод из FINISHED/REJECTED в ARCHIVED)."""
        experiment = await self.get_experiment(experiment_id)

        if experiment.created_by_id != user_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на архивацию этого эксперимента",
            )

        self._transition(experiment, ExperimentStatus.ARCHIVED)
        await self.experiment_repo.update(experiment)
