import hashlib
import logging
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ApiHTTPException, ErrorCode, FlagError
from app.models.decide import Decision
from app.models.experiment import Variant
from app.repositories.decide import DecisionRepository
from app.repositories.experiment import ExperimentRepository
from app.repositories.feature_flag import FeatureFlagRepository
from app.schemas.decide import DecideRequest, DecideResponse, FlagDecision
from app.services.targeting_service import TargetingService
from app.utils.logging_utils import log_event


class DecisionService:
    """Принятие решений по флагам для субъекта."""

    MAX_ACTIVE_EXPERIMENTS_PER_SUBJECT = 2
    COOLDOWN_DAYS = 7
    MAX_EXPERIMENTS_BEFORE_COOLDOWN = 3

    def __init__(self, db: AsyncSession):
        self.db = db
        self.logger = logging.getLogger(__name__)
        self.decision_repository = DecisionRepository(db)
        self.feature_flag_repository = FeatureFlagRepository(db)
        self.experiment_repository = ExperimentRepository(db)
        self.targeting_service = TargetingService()

    async def decide(self, request: DecideRequest) -> tuple[DecideResponse, int]:
        """Вернуть решения по всем запрошенным флагам."""
        decisions: dict[str, FlagDecision] = {}
        errors: dict[str, FlagError] = {}
        log_event(
            self.logger,
            level=logging.INFO,
            event="decide.request",
            service="ab-api",
            subject_id=request.subject_id,
            flags_count=len(request.flags),
        )

        cooldown_active = await self._is_in_cooldown(request.subject_id)
        candidates: dict[str, SimpleNamespace] = {}
        experiment_candidates: list[tuple[str, int]] = []

        for flag_key in request.flags:
            try:
                candidate = await self._build_candidate(
                    flag_key, request.subject_id, request.context, cooldown_active
                )
                candidates[flag_key] = candidate
                if not candidate.is_default:
                    score = self._priority_score(
                        request.subject_id, candidate.experiment_id, candidate.salt
                    )
                    experiment_candidates.append((flag_key, score))
            except ApiHTTPException as e:
                errors[flag_key] = FlagError(flag_key=flag_key, error=e.api_code)

        if experiment_candidates:
            experiment_candidates.sort(key=lambda item: item[1])
            allowed_flags = {
                flag_key
                for flag_key, _ in experiment_candidates[: self.MAX_ACTIVE_EXPERIMENTS_PER_SUBJECT]
            }
            for flag_key, candidate in candidates.items():
                if not candidate.is_default and flag_key not in allowed_flags:
                    candidate.is_default = True
                    candidate.experiment_id = None
                    candidate.variant_id = None
                    candidate.value = candidate.flag.default_value

        for flag_key, candidate in candidates.items():
            if flag_key in errors:
                continue
            decisions[flag_key] = await self._save_decision(
                candidate, request.subject_id, request.context
            )

        status_code = 200 if not errors else 207
        log_event(
            self.logger,
            level=logging.INFO,
            event="decide.completed",
            service="ab-api",
            subject_id=request.subject_id,
            status_code=status_code,
            decisions_count=len(decisions),
            errors_count=len(errors),
        )
        return DecideResponse(decisions=decisions, errors=errors), status_code

    async def _build_candidate(
        self, flag_key: str, subject_id: str, context: dict, cooldown_active: bool
    ) -> SimpleNamespace:
        """Собрать кандидата решения для одного флага."""
        flag = await self.feature_flag_repository.get_by_key(flag_key)
        if not flag:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.FLAG_NOT_FOUND,
                message=f"Флаг '{flag_key}' не найден",
            )

        experiment = await self.experiment_repository.get_active_by_flag_key(flag_key)
        if cooldown_active:
            return self._default_candidate(flag)

        if not experiment:
            return self._default_candidate(flag)

        version = experiment.current_version
        if not version:
            return self._default_candidate(flag)

        if not self.targeting_service.matches_targeting(version.targeting_rules, context):
            return self._default_candidate(flag)

        if not self._in_traffic(subject_id, version.salt, version.traffic_percentage):
            return self._default_candidate(flag)

        variant = self._pick_variant(subject_id, version.salt, version.variants)
        if not variant:
            return self._default_candidate(flag)

        return SimpleNamespace(
            flag=flag,
            is_default=False,
            value=variant.value,
            experiment_id=experiment.id,
            variant_id=variant.id,
            salt=version.salt,
        )

    @staticmethod
    def _default_candidate(flag: Any) -> SimpleNamespace:
        return SimpleNamespace(
            flag=flag,
            is_default=True,
            value=flag.default_value,
            experiment_id=None,
            variant_id=None,
            salt=None,
        )

    async def _save_decision(
        self, candidate: SimpleNamespace, subject_id: str, context: dict
    ) -> FlagDecision:
        existing = await self.decision_repository.get_latest_decision(
            subject_id=subject_id,
            flag_key=candidate.flag.key,
            experiment_id=candidate.experiment_id,
            variant_id=candidate.variant_id,
            is_default=candidate.is_default,
        )
        if existing:
            return FlagDecision(
                value=existing.value,
                decision_id=existing.id,
                experiment_id=existing.experiment_id,
                variant_id=existing.variant_id,
            )

        decision = Decision(
            id=str(uuid4()),
            subject_id=subject_id,
            flag_key=candidate.flag.key,
            experiment_id=candidate.experiment_id,
            variant_id=candidate.variant_id,
            value=candidate.value,
            is_default=candidate.is_default,
            context=context,
        )
        saved = await self.decision_repository.create(decision)
        return FlagDecision(
            value=saved.value,
            decision_id=saved.id,
            experiment_id=saved.experiment_id,
            variant_id=saved.variant_id,
        )

    async def _is_in_cooldown(self, subject_id: str) -> bool:
        since = datetime.utcnow() - timedelta(days=self.COOLDOWN_DAYS)
        count = await self.decision_repository.count_experiment_decisions_since(subject_id, since)
        return count >= self.MAX_EXPERIMENTS_BEFORE_COOLDOWN

    @staticmethod
    def _priority_score(subject_id: str, experiment_id: str, salt: str | None) -> int:
        raw = f"{subject_id}:{experiment_id}:{salt or ''}:priority".encode()
        return int(hashlib.md5(raw).hexdigest(), 16)

    @staticmethod
    def _in_traffic(subject_id: str, salt: str, traffic_percentage: int) -> bool:
        """Проверить попадание в трафик по детерминированному хэшу."""
        if traffic_percentage >= 100:
            return True
        if traffic_percentage <= 0:
            return False

        raw = f"{subject_id}:{salt}:traffic".encode()
        hash_int = int(hashlib.md5(raw).hexdigest(), 16)
        bucket = hash_int % 100
        return bucket < traffic_percentage

    @staticmethod
    def _pick_variant(subject_id: str, salt: str, variants: list[Variant]) -> Variant | None:
        """Выбрать вариант по весам и детерминированному хэшу."""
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
