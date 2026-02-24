from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.celery_app import celery_app
from app.core.config import settings
from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.notification_channel import NotificationChannel, NotificationChannelType
from app.models.notification_event import (
    NotificationEvent,
    NotificationEventType,
    NotificationSeverity,
)
from app.models.notification_rule import NotificationRule, NotificationSourceType
from app.repositories.notification_channel import NotificationChannelRepository
from app.repositories.notification_dispatch import NotificationDispatchRepository
from app.repositories.notification_event import NotificationEventRepository
from app.repositories.notification_rule import NotificationRuleRepository
from app.schemas.notification import (
    NotificationChannelCreate,
    NotificationChannelUpdate,
    NotificationRuleCreate,
    NotificationRuleUpdate,
    is_valid_telegram_chat_id,
)


class _SafeDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


@dataclass
class NotificationRoute:
    rule: NotificationRule
    channel: NotificationChannel
    message: str


class NotificationService:
    """Сервис управления правилами/каналами и эмиссией notification-событий."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.logger = logging.getLogger(__name__)
        self.channel_repo = NotificationChannelRepository(db)
        self.rule_repo = NotificationRuleRepository(db)
        self.event_repo = NotificationEventRepository(db)
        self.dispatch_repo = NotificationDispatchRepository(db)

    async def create_channel(
        self, data: NotificationChannelCreate, user_id: str
    ) -> NotificationChannel:
        """Создать канал доставки уведомлений.

        Args:
            data: Данные канала.
            user_id: Идентификатор пользователя-автора.

        Returns:
            Созданный канал уведомлений.
        """
        await self._ensure_unique_channel_name(data.name)

        if data.channel_type == NotificationChannelType.TELEGRAM:
            self._validate_telegram_destination(data.destination)

        channel = NotificationChannel(
            name=data.name,
            channel_type=data.channel_type,
            destination=data.destination,
            is_active=data.is_active,
            created_by_id=user_id,
        )
        return await self.channel_repo.create(channel)

    async def list_channels(self) -> list[NotificationChannel]:
        """Вернуть список всех каналов уведомлений."""
        return await self.channel_repo.list_all()

    async def update_channel(
        self, channel_id: str, data: NotificationChannelUpdate
    ) -> NotificationChannel:
        """Обновить существующий канал уведомлений.

        Args:
            channel_id: Идентификатор канала.
            data: Частичные данные обновления.

        Returns:
            Обновленный канал.
        """
        channel = await self._get_channel_or_404(channel_id)

        if data.name is not None and data.name != channel.name:
            await self._ensure_unique_channel_name(data.name)
            channel.name = data.name

        if data.destination is not None:
            self._validate_channel_destination(channel.channel_type, data.destination)
            channel.destination = data.destination
        if data.is_active is not None:
            channel.is_active = data.is_active

        return await self.channel_repo.update(channel)

    async def delete_channel(self, channel_id: str) -> None:
        """Удалить канал уведомлений по идентификатору."""
        deleted = await self.channel_repo.delete(channel_id)
        if not deleted:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.NOT_FOUND,
                message="Канал уведомлений не найден",
            )

    async def create_rule(self, data: NotificationRuleCreate, user_id: str) -> NotificationRule:
        """Создать новое правило уведомлений.

        Args:
            data: Параметры правила.
            user_id: Идентификатор автора.

        Returns:
            Созданное правило с подгруженными каналами.
        """
        await self._ensure_unique_rule_name(data.name)
        channels = await self._load_required_channels(data.channel_ids)

        rule = NotificationRule(
            name=data.name,
            is_active=data.is_active,
            source_type=data.source_type,
            source_value=data.source_value,
            event_types=self._enum_values(data.event_types),
            severities=self._enum_values(data.severities),
            metric_names=data.metric_names,
            environments=data.environments,
            active_from_hour_utc=data.active_from_hour_utc,
            active_to_hour_utc=data.active_to_hour_utc,
            dedup_window_seconds=data.dedup_window_seconds,
            rate_limit_count=data.rate_limit_count,
            rate_limit_window_seconds=data.rate_limit_window_seconds,
            grouping_enabled=data.grouping_enabled,
            message_template=data.message_template,
            created_by_id=user_id,
        )
        rule.channels = channels
        self.db.add(rule)
        await self.db.commit()
        return await self._reload_rule_or_500(rule.id, "созданное")

    async def list_rules(self) -> list[NotificationRule]:
        """Вернуть список правил с каналами."""
        return await self.rule_repo.list_with_channels()

    async def get_rule(self, rule_id: str) -> NotificationRule:
        """Получить правило уведомлений по идентификатору."""
        rule = await self.rule_repo.get_with_channels(rule_id)
        if not rule:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.NOT_FOUND,
                message="Правило уведомлений не найдено",
            )
        return rule

    async def update_rule(self, rule_id: str, data: NotificationRuleUpdate) -> NotificationRule:
        """Обновить правило уведомлений.

        Args:
            rule_id: Идентификатор правила.
            data: Частичные данные обновления.

        Returns:
            Обновленное правило.
        """
        rule = await self.get_rule(rule_id)

        if data.name is not None and data.name != rule.name:
            await self._ensure_unique_rule_name(data.name)
            rule.name = data.name

        if data.is_active is not None:
            rule.is_active = data.is_active
        if data.source_type is not None:
            rule.source_type = data.source_type
        if data.source_value is not None:
            rule.source_value = data.source_value
        if data.event_types is not None:
            rule.event_types = self._enum_values(data.event_types)
        if data.severities is not None:
            rule.severities = self._enum_values(data.severities)
        if data.metric_names is not None:
            rule.metric_names = data.metric_names
        if data.environments is not None:
            rule.environments = data.environments
        if data.active_from_hour_utc is not None:
            rule.active_from_hour_utc = data.active_from_hour_utc
        if data.active_to_hour_utc is not None:
            rule.active_to_hour_utc = data.active_to_hour_utc
        if data.dedup_window_seconds is not None:
            rule.dedup_window_seconds = data.dedup_window_seconds
        if data.rate_limit_count is not None:
            rule.rate_limit_count = data.rate_limit_count
        if data.rate_limit_window_seconds is not None:
            rule.rate_limit_window_seconds = data.rate_limit_window_seconds
        if data.grouping_enabled is not None:
            rule.grouping_enabled = data.grouping_enabled
        if data.message_template is not None:
            rule.message_template = data.message_template
        if data.channel_ids is not None:
            rule.channels = await self._load_required_channels(data.channel_ids)

        await self.db.commit()
        return await self._reload_rule_or_500(rule.id, "обновленное")

    async def delete_rule(self, rule_id: str) -> None:
        """Удалить правило уведомлений."""
        deleted = await self.rule_repo.delete(rule_id)
        if not deleted:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.NOT_FOUND,
                message="Правило уведомлений не найдено",
            )

    async def emit_event(
        self,
        *,
        event_type: NotificationEventType,
        severity: NotificationSeverity = NotificationSeverity.INFO,
        experiment_id: str | None = None,
        flag_key: str | None = None,
        owner_id: str | None = None,
        metric_name: str | None = None,
        payload: dict[str, Any] | None = None,
        occurred_at: datetime | None = None,
        environment: str | None = None,
        enqueue: bool = True,
    ) -> NotificationEvent:
        """Зафиксировать событие и отправить его в асинхронный dispatch-контур.

        Args:
            event_type: Тип события уведомления.
            severity: Уровень критичности.
            experiment_id: Идентификатор эксперимента.
            flag_key: Ключ флага.
            owner_id: Владелец события.
            metric_name: Имя метрики.
            payload: Дополнительные данные события.
            occurred_at: Время возникновения события.
            environment: Окружение (dev/stage/prod).
            enqueue: Признак отправки задачи в Celery.

        Returns:
            Созданное событие уведомления.
        """
        event = NotificationEvent(
            event_type=event_type,
            severity=severity,
            experiment_id=experiment_id,
            flag_key=flag_key,
            owner_id=owner_id,
            metric_name=metric_name,
            payload=payload or {},
            occurred_at=occurred_at or datetime.utcnow(),
            environment=environment or settings.APP_ENV,
        )
        self.db.add(event)
        await self.db.commit()
        await self.db.refresh(event)

        if enqueue:
            try:
                celery_app.send_task("dispatch_notification_event", args=[event.id])
            except Exception:
                self.logger.exception("Не удалось отправить notification event в Celery")
                try:
                    from app.utils.notification_dispatcher import NotificationDispatcher

                    dispatcher = NotificationDispatcher(self.db)
                    await dispatcher.dispatch_event(event.id)
                except Exception:
                    self.logger.exception("Не удалось выполнить fallback dispatch")

        return event

    async def get_event(self, event_id: str) -> NotificationEvent | None:
        """Получить событие уведомления по идентификатору."""
        return await self.event_repo.get_by_id(event_id)

    async def match_routes(self, event: NotificationEvent) -> list[NotificationRoute]:
        """Подобрать список маршрутов rule->channel для события."""
        rules = await self.rule_repo.list_active_with_channels()
        routes: list[NotificationRoute] = []

        for rule in rules:
            if not self._rule_matches_event(rule, event):
                continue

            message = self.render_message(rule, event)
            for channel in rule.channels:
                if not channel.is_active:
                    continue
                routes.append(NotificationRoute(rule=rule, channel=channel, message=message))

        return routes

    def render_message(self, rule: NotificationRule, event: NotificationEvent) -> str:
        """Сформировать текст сообщения на основе шаблона правила."""
        template = rule.message_template or self._default_message(event)
        context = self._build_template_context(event)
        try:
            return template.format_map(_SafeDict(context))
        except Exception:
            self.logger.exception("Не удалось применить message template для rule=%s", rule.id)
            return self._default_message(event)

    async def list_history(
        self,
        *,
        status: Any | None = None,
        event_type: Any | None = None,
        experiment_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[tuple[Any, Any]]:
        """Вернуть историю dispatch-операций с фильтрами."""
        return await self.dispatch_repo.list_history(
            status=status,
            event_type=event_type,
            experiment_id=experiment_id,
            limit=limit,
            offset=offset,
        )

    async def _ensure_unique_channel_name(self, name: str) -> None:
        existing = await self.channel_repo.get_by_name(name)
        if existing:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message=f"Канал '{name}' уже существует",
            )

    async def _get_channel_or_404(self, channel_id: str) -> NotificationChannel:
        channel = await self.channel_repo.get(channel_id)
        if not channel:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.NOT_FOUND,
                message="Канал уведомлений не найден",
            )
        return channel

    async def _ensure_unique_rule_name(self, name: str) -> None:
        existing = await self.rule_repo.get_by_name(name)
        if existing:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message=f"Правило '{name}' уже существует",
            )

    async def _reload_rule_or_500(self, rule_id: str, label: str) -> NotificationRule:
        loaded = await self.rule_repo.get_with_channels(rule_id)
        if not loaded:
            raise ApiHTTPException(
                status_code=500,
                code=ErrorCode.INTERNAL_SERVER_ERROR,
                message=f"Не удалось загрузить {label} правило",
            )
        return loaded

    @staticmethod
    def _enum_values(items: list[Any]) -> list[str]:
        return [item.value for item in items]

    async def _load_required_channels(self, channel_ids: list[str]) -> list[NotificationChannel]:
        channels = await self._load_channels(channel_ids)
        if not channels:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="Для правила нужен минимум один канал",
            )
        return channels

    def _validate_channel_destination(
        self, channel_type: NotificationChannelType, destination: str
    ) -> None:
        if channel_type == NotificationChannelType.TELEGRAM:
            self._validate_telegram_destination(destination)

    async def _load_channels(self, channel_ids: list[str]) -> list[NotificationChannel]:
        channels: list[NotificationChannel] = []
        for channel_id in channel_ids:
            channel = await self.channel_repo.get(channel_id)
            if not channel:
                raise ApiHTTPException(
                    status_code=404,
                    code=ErrorCode.NOT_FOUND,
                    message=f"Канал '{channel_id}' не найден",
                )
            channels.append(channel)
        return channels

    def _rule_matches_event(self, rule: NotificationRule, event: NotificationEvent) -> bool:
        if not rule.is_active:
            return False
        if not self._match_source(rule, event):
            return False
        if rule.event_types and event.event_type.value not in set(rule.event_types):
            return False
        if rule.severities and event.severity.value not in set(rule.severities):
            return False
        if rule.metric_names and (event.metric_name or "") not in set(rule.metric_names):
            return False
        if rule.environments and event.environment not in set(rule.environments):
            return False
        return self._is_in_active_hours(rule, event.occurred_at)

    def _match_source(self, rule: NotificationRule, event: NotificationEvent) -> bool:
        if rule.source_type == NotificationSourceType.ALL:
            return True

        source_value = (rule.source_value or "").strip()
        if not source_value:
            return False

        if rule.source_type == NotificationSourceType.EXPERIMENT:
            return event.experiment_id == source_value
        if rule.source_type == NotificationSourceType.FLAG:
            return event.flag_key == source_value
        if rule.source_type == NotificationSourceType.OWNER:
            return event.owner_id == source_value
        return False

    @staticmethod
    def _is_in_active_hours(rule: NotificationRule, event_time: datetime) -> bool:
        if rule.active_from_hour_utc is None or rule.active_to_hour_utc is None:
            return True

        current_hour = event_time.hour
        from_hour = rule.active_from_hour_utc
        to_hour = rule.active_to_hour_utc
        if from_hour == to_hour:
            return True
        if from_hour < to_hour:
            return from_hour <= current_hour < to_hour
        return current_hour >= from_hour or current_hour < to_hour

    @staticmethod
    def _build_template_context(event: NotificationEvent) -> dict[str, Any]:
        context: dict[str, Any] = {
            "event_id": event.id,
            "event_type": event.event_type.value,
            "severity": event.severity.value,
            "experiment_id": event.experiment_id,
            "flag_key": event.flag_key,
            "owner_id": event.owner_id,
            "metric_name": event.metric_name,
            "environment": event.environment,
            "occurred_at": event.occurred_at.isoformat(),
        }
        for key, value in (event.payload or {}).items():
            if isinstance(key, str):
                context[key] = value
        return context

    @staticmethod
    def _default_message(event: NotificationEvent) -> str:
        return (
            f"[{event.severity.value}] {event.event_type.value}; "
            f"experiment={event.experiment_id or '-'}; "
            f"flag={event.flag_key or '-'}; "
            f"metric={event.metric_name or '-'}; "
            f"env={event.environment}"
        )

    @staticmethod
    def _telegram_bot_id_from_token(token: str | None) -> str | None:
        if not token:
            return None
        prefix = token.split(":", 1)[0].strip()
        if not prefix:
            return None
        try:
            int(prefix)
        except ValueError:
            return None
        return prefix

    def _validate_telegram_destination(self, destination: str) -> None:
        if not is_valid_telegram_chat_id(destination):
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message=(
                    "Для TELEGRAM канала destination должен быть chat_id "
                    "(целое число, например -1001234567890)"
                ),
            )

        bot_id = self._telegram_bot_id_from_token(settings.NOTIFY_TELEGRAM_BOT_TOKEN)
        if bot_id and destination.strip() == bot_id:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message=(
                    "destination совпадает с ID самого бота. "
                    "Укажите chat_id пользователя или группы, где бот добавлен."
                ),
            )
