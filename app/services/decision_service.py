import hashlib
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode, FlagError
from app.models.decide import Decision
from app.models.experiment import Variant
from app.models.feature_flag import FeatureFlag
from app.repositories.decide import DecisionRepository
from app.repositories.experiment import ExperimentRepository
from app.repositories.feature_flag import FeatureFlagRepository
from app.schemas.decide import DecideRequest, DecideResponse, FlagDecision


class DecisionService:
    """Сервис для принятия решений. (К какой группе относить пользователя)"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.decision_repository = DecisionRepository(db)
        self.feature_flag_repository = FeatureFlagRepository(db)
        self.experiment_repository = ExperimentRepository(db)

    async def decide(self, request: DecideRequest) -> tuple[DecideResponse, int]:
        """Принять решение для каждого флага из запроса.

        Returns:
            tuple: (DecideResponse, HTTP status code)
                200 — все флаги обработаны успешно
                207 — часть флагов завершилась ошибкой
        """
        decisions: dict[str, FlagDecision] = {}
        errors: dict[str, FlagError] = {}

        for flag_key in request.flags:
            try:
                decisions[flag_key] = await self._decide_for_flag(
                    flag_key, request.subject_id, request.context
                )
            except ApiHTTPException as e:
                errors[flag_key] = FlagError(flag_key=flag_key, error=e.api_code)

        status_code = 200 if not errors else 207
        return DecideResponse(decisions=decisions, errors=errors), status_code

    async def _decide_for_flag(self, flag_key: str, subject_id: str, context: dict) -> FlagDecision:
        """Принять решение для одного флага.

        Args:
            flag_key: Ключ feature flag
            subject_id: Идентификатор субъекта (пользователь, устройство и т.д.)
            context: Контекст запроса для проверки targeting_rules (например, {"country": "RU"})

        Returns:
            FlagDecision: Принятое решение с value и decision_id

        Raises:
            ApiHTTPException: Если флаг с указанным ключом не найден
        """
        # 1. Загрузить флаг
        flag = await self.feature_flag_repository.get_by_key(flag_key)
        if not flag:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.FLAG_NOT_FOUND,
                message=f"Флаг '{flag_key}' не найден",
            )

        # 2. Найти активный эксперимент
        experiment = await self.experiment_repository.get_active_by_flag_key(flag_key)
        if not experiment:
            return await self._save_and_return_default(flag, subject_id, context)

        # 3. Проверить targeting_rules
        if not self._matches_targeting(experiment.targeting_rules, context):
            return await self._save_and_return_default(flag, subject_id, context)

        # 4. Проверить попадание в трафик
        if not self._in_traffic(subject_id, experiment.salt, experiment.traffic_percentage):
            return await self._save_and_return_default(flag, subject_id, context)

        # 5. Детерминированно выбрать вариант по весам
        variant = self._pick_variant(subject_id, experiment.salt, experiment.variants)
        if not variant:
            return await self._save_and_return_default(flag, subject_id, context)

        # 6. Сохранить решение
        decision = Decision(
            id=str(uuid4()),
            subject_id=subject_id,
            flag_key=flag_key,
            experiment_id=experiment.id,
            variant_id=variant.id,
            value=variant.value,
            is_default=False,
            context=context,
        )
        saved = await self.decision_repository.create(decision)

        # 7. Вернуть результат
        return FlagDecision(
            value=saved.value,
            decision_id=saved.id,
            experiment_id=saved.experiment_id,
            variant_id=saved.variant_id,
        )

    async def _save_and_return_default(
        self, flag: FeatureFlag, subject_id: str, context: dict
    ) -> FlagDecision:
        """Сохранить решение с default-значением флага и вернуть его.

        Вызывается когда: нет активного эксперимента, пользователь не прошёл
        таргетинг или не попал в трафик.

        Args:
            flag: Объект feature flag с default_value
            subject_id: Идентификатор субъекта
            context: Контекст запроса для сохранения в аудите

        Returns:
            FlagDecision: Решение с default-значением и is_default=True
        """
        decision = Decision(
            id=str(uuid4()),
            subject_id=subject_id,
            flag_key=flag.key,
            value=flag.default_value,
            is_default=True,
            context=context,
            experiment_id=None,
            variant_id=None,
        )
        saved = await self.decision_repository.create(decision)
        return FlagDecision(
            value=saved.value,
            decision_id=saved.id,
            experiment_id=None,
            variant_id=None,
        )

    @staticmethod
    def _matches_targeting(targeting_rules: dict | None, context: dict) -> bool:
        """Проверить, проходит ли контекст правила таргетинга.

        Args:
            targeting_rules: Правила таргетинга из эксперимента.
                Формат: {"country": ["RU", "BY"], "segment": ["premium"]}.
                Если None или пустой — все пользователи проходят.
            context: Контекст запроса от клиента.
                Формат: {"country": "RU", "segment": "premium"}.

        Returns:
            bool: True если пользователь проходит все правила, иначе False
        """
        if not targeting_rules:
            return True

        for rule_key, allowed_values in targeting_rules.items():
            context_value = context.get(rule_key)
            if context_value is None:
                return False
            # allowed_values может быть списком или скалярным значением
            if isinstance(allowed_values, list):
                if context_value not in allowed_values:
                    return False
            else:
                if context_value != allowed_values:
                    return False

        return True

    @staticmethod
    def _in_traffic(subject_id: str, salt: str, traffic_percentage: int) -> bool:
        """Проверить, попадает ли пользователь в заданный процент трафика.

        Детерминированно: один и тот же subject_id всегда даёт одинаковый bucket.

        Args:
            subject_id: Идентификатор субъекта
            salt: Соль эксперимента для изоляции хэшей между экспериментами
            traffic_percentage: Процент трафика (0–100)

        Returns:
            bool: True если пользователь попадает в трафик
        """
        if traffic_percentage >= 100:
            return True
        if traffic_percentage <= 0:
            return False

        raw = f"{subject_id}:{salt}:traffic".encode()
        hash_int = int(hashlib.md5(raw).hexdigest(), 16)
        bucket = hash_int % 100  # 0..99
        return bucket < traffic_percentage

    @staticmethod
    def _pick_variant(subject_id: str, salt: str, variants: list[Variant]) -> Variant | None:
        """Детерминированно выбрать вариант по весам.

        Args:
            subject_id: Идентификатор субъекта
            salt: Соль эксперимента
            variants: Список вариантов эксперимента с весами

        Returns:
            Variant | None: Выбранный вариант или None если список пустой

        Example:
            Варианты [weight=50, weight=50] → total=100
            bucket 0..49 → вариант A, bucket 50..99 → вариант B
        """
        if not variants:
            return None

        total_weight = sum(v.weight for v in variants)
        if total_weight <= 0:
            return None

        raw = f"{subject_id}:{salt}:variant".encode()
        hash_int = int(hashlib.md5(raw).hexdigest(), 16)
        bucket = hash_int % total_weight

        cumulative = 0
        for variant in variants:
            cumulative += variant.weight
            if bucket < cumulative:
                return variant

        return variants[-1]
