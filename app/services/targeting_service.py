from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import status

from app.core.exceptions import ApiHTTPException, ErrorCode
from app.utils.dsl_engine import DEFAULT_TARGETING_CONFIG, TargetingDslConfig, TargetingDslEngine


@dataclass(frozen=True)
class TargetingRule:
    """Структура правила таргетинга."""

    name: str
    dsl_expression: str
    normalized_dsl: str
    enabled: bool = True
    priority: int = 100
    description: str | None = None


class TargetingService:
    """Сервис для управления и проверки DSL-правил таргетинга."""

    def __init__(self, config: TargetingDslConfig | None = None) -> None:
        """Инициализирует сервис.

        Args:
            config: Конфигурация DSL-движка. Если не передана, используется
                конфиг по умолчанию.
        """
        self._engine = TargetingDslEngine(config or DEFAULT_TARGETING_CONFIG)
        self._rules: dict[str, TargetingRule] = {}

    def matches_targeting(self, targeting_rules: dict | None, context: dict[str, Any]) -> bool:
        """Проверяет таргетинг из поля experiment.targeting_rules.

        Args:
            targeting_rules: Поддерживаемый формат:
                {"dsl": "<выражение>"}.
                Если None/пусто, доступ открыт всем.
                Для обратной совместимости поддерживается и legacy-словарь.
            context: Контекст пользователя.

        Returns:
            bool: True если контекст проходит таргетинг, иначе False.
        """
        if not targeting_rules:
            return True

        dsl = targeting_rules.get("dsl")
        if isinstance(dsl, str) and dsl.strip():
            return self._engine.evaluate(dsl, self._normalize_context(context))
        raise ApiHTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code=ErrorCode.BAD_REQUEST,
            message="Невалидный формат таргетинга",
        )

    @staticmethod
    def _normalize_context(context: dict[str, Any]) -> dict[str, Any]:
        """Backward-compatible context normalization for DSL fields.

        Supports legacy top-level user attributes:
        country/region/age/is_employee/birthday -> user.<field>
        """
        if not isinstance(context, dict):
            return {"user": {}}

        normalized = dict(context)
        user_ctx_raw = normalized.get("user")
        user_ctx = dict(user_ctx_raw) if isinstance(user_ctx_raw, dict) else {}

        legacy_user_fields = (
            "country",
            "region",
            "age",
            "is_employee",
            "birthday",
        )
        for field_name in legacy_user_fields:
            if field_name not in user_ctx and field_name in normalized:
                user_ctx[field_name] = normalized[field_name]

        normalized["user"] = user_ctx
        return normalized
