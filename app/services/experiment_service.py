import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models import UserRole
from app.models.experiment import (
    Experiment,
    ExperimentHistory,
    ExperimentResolution,
    ExperimentVersion,
    Variant,
)
from app.models.feature_flag import FlagValueType
from app.models.metric import Metric
from app.models.notification_event import NotificationEventType, NotificationSeverity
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
from app.services.notification_service import NotificationService

ALLOWED_TRANSITIONS = {
    ExperimentStatus.DRAFT: {ExperimentStatus.PENDING_APPROVAL},
    ExperimentStatus.PENDING_APPROVAL: {
        ExperimentStatus.APPROVED,
        ExperimentStatus.REJECTED,
        ExperimentStatus.DRAFT,  # запрос доработок
    },
    ExperimentStatus.APPROVED: {ExperimentStatus.ACTIVE},
    ExperimentStatus.ACTIVE: {ExperimentStatus.PAUSED, ExperimentStatus.FINISHED},
    ExperimentStatus.PAUSED: {ExperimentStatus.ACTIVE, ExperimentStatus.FINISHED},
    ExperimentStatus.FINISHED: {ExperimentStatus.ARCHIVED},
    ExperimentStatus.REJECTED: {ExperimentStatus.DRAFT, ExperimentStatus.ARCHIVED},
    ExperimentStatus.ARCHIVED: set(),
}


class ExperimentService:
    """Сервис для управления жизненным циклом экспериментов."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.logger = logging.getLogger(__name__)
        self.experiment_repo = ExperimentRepository(db)
        self.flag_repo = FeatureFlagRepository(db)
        self.approval_service = ApprovalService(db)
        self.user_repo = UserRepository(db)
        self.notification_service = NotificationService(db)

    async def _emit_lifecycle_event(
        self,
        *,
        event_type: NotificationEventType,
        experiment: Experiment,
        payload: dict[str, str] | None = None,
    ) -> None:
        try:
            await self.notification_service.emit_event(
                event_type=event_type,
                severity=NotificationSeverity.INFO,
                experiment_id=experiment.id,
                flag_key=experiment.flag_key,
                owner_id=experiment.created_by_id,
                payload=payload or {},
            )
        except Exception:
            self.logger.exception(
                "Не удалось отправить lifecycle уведомление для experiment_id=%s",
                experiment.id,
            )

    def _transition(self, version: ExperimentVersion, target_status: ExperimentStatus) -> None:
        """Проверить и выполнить переход статуса эксперимента.

        Args:
            version: Версия эксперимента
            target_status: Целевой статус для перехода

        Raises:
            ApiHTTPException: Если переход недопустим
        """
        allowed = ALLOWED_TRANSITIONS.get(version.status, set())
        if target_status not in allowed:
            raise ApiHTTPException(
                status_code=409,
                code=ErrorCode.EXPERIMENT_INVALID_STATUS_TRANSITION,
                message=f"Недопустимый переход статуса: {version.status} -> {target_status}",
            )
        version.status = target_status

    async def _load_metrics_by_names(self, metric_names: list[str]) -> list[Metric]:
        if not metric_names:
            return []
        result = await self.db.execute(select(Metric).where(Metric.name.in_(metric_names)))
        metrics = list(result.scalars().all())
        if len(metrics) != len(set(metric_names)):
            found_names = {metric.name for metric in metrics}
            missing = [
                metric_name for metric_name in metric_names if metric_name not in found_names
            ]
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message=f"Метрики не найдены: {', '.join(missing)}",
            )
        return metrics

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

        if await self.experiment_repo.has_active_for_flag(data.flag_key):
            raise ApiHTTPException(
                status_code=409,
                code=ErrorCode.BAD_REQUEST,
                message=f"Для флага '{data.flag_key}' уже есть активный или поставленный на паузу эксперимент",
            )

        # 2. Проверить уникальность имен вариантов
        variant_names = [v.name for v in data.variants]
        if len(variant_names) != len(set(variant_names)):
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.VARIANT_NAME_DUPLICATE,
                message="Имена вариантов должны быть уникальными",
            )

        # 3. Проверить, что есть хотя бы один вариант
        if not data.variants:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.EXPERIMENT_NO_VARIANTS,
                message="Эксперимент должен содержать варианты",
            )

        # 4. Проверить сумму весов (должна совпадать с долей аудитории эксперимента)
        total_weight = sum(v.weight for v in data.variants)
        if total_weight != data.traffic_percentage:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.EXPERIMENT_WEIGHTS_INVALID,
                message=(
                    "Сумма весов вариантов должна совпадать с долей аудитории эксперимента "
                    f"({data.traffic_percentage}), получено {total_weight}"
                ),
            )

        # 5. Проверить ровно один контрольный вариант
        control_count = sum(1 for v in data.variants if v.is_control)
        if control_count != 1:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="Эксперимент должен содержать ровно один контрольный вариант (is_control=True)",
            )
        # Проверяем, что значения вариантов соответствуют типу флага
        for variant in data.variants:
            if not self._matches_value_type(variant.value, flag.value_type):
                raise ApiHTTPException(
                    status_code=400,
                    code=ErrorCode.BAD_REQUEST,
                    message="Значение варианта не соответствует типу флага",
                )
        # Контрольный вариант должен совпадать с дефолтным значением флага
        control_variant = next(v for v in data.variants if v.is_control)
        if not self._values_equal_for_type(
            control_variant.value, flag.default_value, flag.value_type
        ):
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="Контрольный вариант должен совпадать с дефолтным значением флага",
            )

        # 6. Проверить целевую метрику
        if not data.target_metrics or len(data.target_metrics) != 1:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="Необходимо указать ровно одну целевую метрику в target_metrics",
            )

        target_metric_name = data.target_metrics[0]
        target_metric = (await self._load_metrics_by_names([target_metric_name]))[0]

        other_metrics = await self._load_metrics_by_names(data.auxiliary_metrics or [])
        stop_metrics = await self._load_metrics_by_names(data.stop_metrics or [])

        # 7. Создать эксперимент (с первой версией)
        experiment = Experiment(
            id=str(uuid.uuid4()),
            name=data.name,
            flag_key=data.flag_key,
            created_by_id=creator_id,
        )

        version = ExperimentVersion(
            id=str(uuid.uuid4()),
            experiment_id=experiment.id,
            version=1,
            status=ExperimentStatus.DRAFT,
            traffic_percentage=data.traffic_percentage,
            targeting_rules=data.targeting_rules.model_dump() if data.targeting_rules else None,
            target_metric_id=target_metric.id,
            salt=uuid.uuid4().hex,
            created_by_id=creator_id,
        )
        # Add version to session before assigning many-to-many relations,
        # otherwise SQLAlchemy emits SAWarning for back-populated collections.
        self.db.add(version)
        version.other_metrics = other_metrics
        version.stop_metrics = stop_metrics

        # 8. Создать варианты
        variants = [
            Variant(
                id=str(uuid.uuid4()),
                experiment_version_id=version.id,
                name=v.name,
                value=v.value,
                weight=v.weight,
                is_control=v.is_control,
            )
            for v in data.variants
        ]
        version.variants = variants

        # Сохраняем в транзакции (важен порядок для FK на current_version_id)
        self.db.add(experiment)
        await self.db.flush()

        # Не трогаем коллекцию experiment.versions, чтобы не провоцировать lazy-load в async ORM.
        experiment.current_version = version

        # 9. Сохранить историю
        history = ExperimentHistory(
            experiment_id=experiment.id,
            experiment_version_id=version.id,
        )
        self.db.add(history)
        await self.db.commit()
        await self.db.refresh(experiment)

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
        current_version = experiment.current_version
        if not current_version:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="У эксперимента отсутствует активная версия",
            )

        if current_version.status != ExperimentStatus.DRAFT:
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

        updated_experiment = False
        if data.name is not None:
            experiment.name = data.name
            updated_experiment = True

        version_update_requested = any(
            [
                data.traffic_percentage is not None,
                data.targeting_rules is not None,
                data.target_metrics is not None,
                data.auxiliary_metrics is not None,
                data.stop_metrics is not None,
            ]
        )

        if not version_update_requested:
            if updated_experiment:
                await self.experiment_repo.update(experiment)
            return await self.get_experiment(experiment.id)

        traffic_percentage = (
            data.traffic_percentage
            if data.traffic_percentage is not None
            else current_version.traffic_percentage
        )

        total_weight = sum(v.weight for v in current_version.variants)
        if total_weight != traffic_percentage:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.EXPERIMENT_WEIGHTS_INVALID,
                message=(
                    "Сумма весов вариантов должна совпадать с долей аудитории эксперимента "
                    f"({traffic_percentage}), получено {total_weight}"
                ),
            )

        targeting_rules = (
            data.targeting_rules.model_dump()
            if data.targeting_rules is not None
            else current_version.targeting_rules
        )

        target_metric_id = current_version.target_metric_id
        if data.target_metrics is not None:
            if len(data.target_metrics) != 1:
                raise ApiHTTPException(
                    status_code=400,
                    code=ErrorCode.BAD_REQUEST,
                    message="Необходимо указать ровно одну целевую метрику в target_metrics",
                )
            target_metric_name = data.target_metrics[0]
            target_metric = (await self._load_metrics_by_names([target_metric_name]))[0]
            target_metric_id = target_metric.id

        other_metrics = current_version.other_metrics
        stop_metrics = current_version.stop_metrics
        if data.auxiliary_metrics is not None:
            other_metrics = await self._load_metrics_by_names(data.auxiliary_metrics)
        if data.stop_metrics is not None:
            stop_metrics = await self._load_metrics_by_names(data.stop_metrics)

        new_version = ExperimentVersion(
            id=str(uuid.uuid4()),
            experiment_id=experiment.id,
            version=current_version.version + 1,
            status=ExperimentStatus.DRAFT,
            traffic_percentage=traffic_percentage,
            targeting_rules=targeting_rules,
            target_metric_id=target_metric_id,
            salt=uuid.uuid4().hex,
            created_by_id=user_id,
        )
        new_version.other_metrics = other_metrics
        new_version.stop_metrics = stop_metrics
        new_version.variants = [
            Variant(
                id=str(uuid.uuid4()),
                experiment_version_id=new_version.id,
                name=v.name,
                value=v.value,
                weight=v.weight,
                is_control=v.is_control,
            )
            for v in current_version.variants
        ]

        self.db.add(new_version)
        experiment.current_version = new_version

        await self.experiment_repo.update(experiment)

        history = ExperimentHistory(
            experiment_id=experiment.id,
            experiment_version_id=new_version.id,
        )
        self.db.add(history)
        await self.db.commit()

        return await self.get_experiment(experiment.id)

    @staticmethod
    def _matches_value_type(value: str | int | float | bool, value_type: FlagValueType) -> bool:
        if value_type == FlagValueType.STRING:
            return isinstance(value, str)
        if value_type == FlagValueType.BOOL:
            return isinstance(value, bool)
        if value_type == FlagValueType.NUMBER:
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        return False

    @staticmethod
    def _values_equal_for_type(
        left: str | int | float | bool,
        right: str | int | float | bool,
        value_type: FlagValueType,
    ) -> bool:
        # Для числового типа сравниваем как float, чтобы 1 и 1.0 считались равными
        if value_type == FlagValueType.NUMBER:
            try:
                return float(left) == float(right)
            except (TypeError, ValueError):
                return False
        return left == right

    async def submit_for_review(self, experiment_id: str, experimenter_id: str) -> None:
        """Отправить эксперимент на ревью (из DRAFT в PENDING_APPROVAL).

        Args:
            experiment_id: ID эксперимента
            experimenter_id: ID пользователя, запрашивающего ревью

        Raises:
            ApiHTTPException: Если у эксперимента меньше двух вариантов
        """
        experiment = await self.get_experiment(experiment_id)
        current_version = experiment.current_version
        if not current_version:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="У эксперимента отсутствует активная версия",
            )

        # Проверяем, что есть минимум 2 варианта для эксперимента (A/B тест минимум 2 группы)
        if len(current_version.variants) < 2:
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

        self._transition(current_version, ExperimentStatus.PENDING_APPROVAL)
        await self.experiment_repo.update(experiment)

        try:
            # Создаем запросы на аппрув
            await self.approval_service.request_approval(experiment_id, experimenter_id)
        except ApiHTTPException:
            # Откат статуса если не удалось создать запросы
            current_version.status = ExperimentStatus.DRAFT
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

        current_version = experiment.current_version
        if not current_version:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="У эксперимента отсутствует активная версия",
            )

        # 1.2 Проверяем допустимость перехода статуса заранее, чтобы вернуть
        # единый контракт ошибок для всех status-transition сценариев.
        allowed = ALLOWED_TRANSITIONS.get(current_version.status, set())
        if ExperimentStatus.ACTIVE not in allowed:
            raise ApiHTTPException(
                status_code=409,
                code=ErrorCode.EXPERIMENT_INVALID_STATUS_TRANSITION,
                message=(
                    "Недопустимый переход статуса: "
                    f"{current_version.status} -> {ExperimentStatus.ACTIVE}"
                ),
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
                status_code=409,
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

        self._transition(current_version, ExperimentStatus.ACTIVE)
        current_version.started_at = datetime.utcnow()
        await self.experiment_repo.update(experiment)
        await self._emit_lifecycle_event(
            event_type=NotificationEventType.EXPERIMENT_STARTED,
            experiment=experiment,
            payload={"action": "launch"},
        )

    async def pause_experiment(self, experiment_id: str, user_id: str) -> None:
        """Приостановить эксперимент (перевод из ACTIVE в PAUSED).

        Args:
            experiment_id: ID эксперимента
            user_id: ID пользователя, приостанавливающего эксперимент
        """

        experiment = await self.get_experiment(experiment_id)
        current_version = experiment.current_version
        if not current_version:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="У эксперимента отсутствует активная версия",
            )

        if experiment.created_by_id != user_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на приостановку этого эксперимента",
            )

        self._transition(current_version, ExperimentStatus.PAUSED)
        await self.experiment_repo.update(experiment)
        await self._emit_lifecycle_event(
            event_type=NotificationEventType.EXPERIMENT_PAUSED,
            experiment=experiment,
            payload={"action": "pause"},
        )

    async def resume_experiment(self, experiment_id: str, user_id: str) -> None:
        """Возобновить эксперимент (перевод из PAUSED в ACTIVE).

        Args:
            experiment_id: ID эксперимента
            user_id: ID пользователя, возобновляющего эксперимент

        Raises:
            ApiHTTPException: Если уже есть другой активный эксперимент для этого флага
        """
        experiment = await self.get_experiment(experiment_id)
        current_version = experiment.current_version
        if not current_version:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="У эксперимента отсутствует активная версия",
            )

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

        self._transition(current_version, ExperimentStatus.ACTIVE)
        await self.experiment_repo.update(experiment)
        await self._emit_lifecycle_event(
            event_type=NotificationEventType.EXPERIMENT_RESUMED,
            experiment=experiment,
            payload={"action": "resume"},
        )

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
        current_version = experiment.current_version
        if not current_version:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="У эксперимента отсутствует активная версия",
            )

        if experiment.created_by_id != user_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на завершение этого эксперимента",
            )

        if finish_data.resolution == ExperimentResolution.ROLLOUT_WINNER:
            if not finish_data.winner_variant_id:
                raise ApiHTTPException(
                    status_code=400,
                    code=ErrorCode.BAD_REQUEST,
                    message="Для резолюции ROLLOUT_WINNER требуется winner_variant_id",
                )
            variant_ids = {v.id for v in current_version.variants}
            if finish_data.winner_variant_id not in variant_ids:
                raise ApiHTTPException(
                    status_code=400,
                    code=ErrorCode.BAD_REQUEST,
                    message="winner_variant_id не принадлежит этому эксперименту",
                )
        else:
            if finish_data.winner_variant_id is not None:
                raise ApiHTTPException(
                    status_code=400,
                    code=ErrorCode.BAD_REQUEST,
                    message="winner_variant_id допустим только при резолюции ROLLOUT_WINNER",
                )

        self._transition(current_version, ExperimentStatus.FINISHED)
        current_version.finished_at = datetime.utcnow()
        current_version.resolution = finish_data.resolution
        current_version.winner_variant_id = finish_data.winner_variant_id
        current_version.finish_comment = finish_data.finish_comment
        await self.experiment_repo.update(experiment)
        await self._emit_lifecycle_event(
            event_type=NotificationEventType.EXPERIMENT_FINISHED,
            experiment=experiment,
            payload={"resolution": finish_data.resolution.value},
        )

    async def archive_experiment(self, experiment_id: str, user_id: str) -> None:
        """Архивировать эксперимент (перевод из FINISHED/REJECTED в ARCHIVED)."""
        experiment = await self.get_experiment(experiment_id)
        current_version = experiment.current_version
        if not current_version:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="У эксперимента отсутствует активная версия",
            )

        if experiment.created_by_id != user_id:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на архивацию этого эксперимента",
            )

        self._transition(current_version, ExperimentStatus.ARCHIVED)
        await self.experiment_repo.update(experiment)
