from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

import aiohttp
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.celery_app import celery_app
from app.core.config import settings
from app.models.notification_channel import NotificationChannel, NotificationChannelType
from app.models.notification_dispatch import NotificationDispatch, NotificationDispatchStatus
from app.models.notification_event import (
    NotificationEvent,
    NotificationEventType,
    NotificationSeverity,
)
from app.models.notification_rule import NotificationRule
from app.repositories.notification_channel import NotificationChannelRepository
from app.repositories.notification_dispatch import NotificationDispatchRepository
from app.repositories.notification_rule import NotificationRuleRepository
from app.services.notification_service import NotificationRoute, NotificationService
from app.utils.notification_noise_control import NotificationNoiseControl


class NotificationDispatcher:
    """Диспетчер доставки уведомлений по каналам.

    Отвечает за:
    - применение шумоподавления,
    - ретраи доставки,
    - запись статусов dispatch,
    - anti-loop защиту для DELIVERY_ERROR.
    """

    def __init__(self, db: AsyncSession):
        self.db = db
        self.logger = logging.getLogger(__name__)
        self.notification_service = NotificationService(db)
        self.rule_repo = NotificationRuleRepository(db)
        self.channel_repo = NotificationChannelRepository(db)
        self.dispatch_repo = NotificationDispatchRepository(db)
        self.noise_control = NotificationNoiseControl()

    async def dispatch_event(self, event_id: str) -> None:
        """Обработать notification-событие и отправить по подходящим маршрутам."""
        event = await self.notification_service.get_event(event_id)
        if not event:
            self.logger.warning("Notification event '%s' not found", event_id)
            return

        routes = await self.notification_service.match_routes(event)
        for route in routes:
            await self._dispatch_route(event, route)

    async def send_rate_limited_summary(
        self, *, rule_id: str, channel_id: str, bucket_start_epoch: int
    ) -> None:
        """Отправить summary о подавленных событиях при rate-limit."""
        rule = await self.rule_repo.get(rule_id)
        channel = await self.channel_repo.get(channel_id)
        if not rule or not channel or not rule.is_active or not channel.is_active:
            return

        suppressed_count = await self.noise_control.pop_suppressed_count(
            rule_id=rule_id,
            channel_id=channel_id,
            bucket_start_epoch=bucket_start_epoch,
        )
        if suppressed_count <= 0:
            return

        minutes = max(1, rule.rate_limit_window_seconds // 60)
        message = (
            f"[{settings.APP_ENV}] Rate limit summary: suppressed {suppressed_count} similar "
            f"notifications in the last {minutes} minute(s)."
        )

        bucket_start = datetime.fromtimestamp(bucket_start_epoch, tz=UTC).replace(tzinfo=None)
        dispatch = await self.dispatch_repo.create_pending(
            event_id=None,
            rule_id=rule.id,
            channel_id=channel.id,
            message=message,
            dedup_key=None,
            bucket_start=bucket_start,
        )

        await self._send_with_retry(
            channel=channel,
            message=message,
            dispatch=dispatch,
            success_status=NotificationDispatchStatus.SUMMARY_SENT,
        )

    async def _dispatch_route(self, event: NotificationEvent, route: NotificationRoute) -> None:
        """Отправить событие по одному маршруту rule->channel."""
        noise_result = await self.noise_control.evaluate(
            rule=route.rule,
            channel=route.channel,
            event=event,
        )

        dispatch = await self.dispatch_repo.create_pending(
            event_id=event.id,
            rule_id=route.rule.id,
            channel_id=route.channel.id,
            message=route.message,
            dedup_key=noise_result.dedup_key,
            bucket_start=noise_result.bucket_start,
        )

        if noise_result.status is not None:
            dispatch.status = noise_result.status
            await self.db.commit()

            if (
                noise_result.status == NotificationDispatchStatus.DROPPED_RATE_LIMIT
                and noise_result.should_schedule_summary
                and noise_result.bucket_start is not None
            ):
                bucket_epoch = int(noise_result.bucket_start.timestamp())
                await self._schedule_summary(
                    rule=route.rule,
                    channel=route.channel,
                    bucket_start_epoch=bucket_epoch,
                )
            return

        if self._should_skip_delivery_error_loop(event=event, channel_id=route.channel.id):
            dispatch.status = NotificationDispatchStatus.SKIPPED_LOOP
            dispatch.error = "anti-loop"
            await self.db.commit()
            return

        sent = await self._send_with_retry(
            channel=route.channel,
            message=route.message,
            dispatch=dispatch,
            success_status=NotificationDispatchStatus.SENT,
        )

        if sent:
            return

        await self.notification_service.emit_event(
            event_type=NotificationEventType.DELIVERY_ERROR,
            severity=NotificationSeverity.WARNING,
            experiment_id=event.experiment_id,
            flag_key=event.flag_key,
            owner_id=event.owner_id,
            metric_name=event.metric_name,
            payload={
                "failed_channel_id": route.channel.id,
                "failed_rule_id": route.rule.id,
                "original_event_id": event.id,
                "error": dispatch.error,
            },
        )

    async def _send_with_retry(
        self,
        *,
        channel: NotificationChannel,
        message: str,
        dispatch: NotificationDispatch,
        success_status: NotificationDispatchStatus,
    ) -> bool:
        """Отправить сообщение в канал с экспоненциальными ретраями."""
        retries = max(1, int(settings.NOTIFY_DELIVERY_MAX_RETRIES))
        timeout = max(1, int(settings.NOTIFY_HTTP_TIMEOUT_SECONDS))

        last_error: str | None = None
        provider_message_id: str | None = None

        for attempt in range(1, retries + 1):
            try:
                provider_message_id = await self._send_to_channel(
                    channel=channel,
                    message=message,
                    timeout_seconds=timeout,
                )
                dispatch.attempt_count = attempt
                dispatch.status = success_status
                dispatch.provider_message_id = provider_message_id
                dispatch.error = None
                dispatch.sent_at = datetime.utcnow()
                await self.db.commit()
                return True
            except Exception as exc:
                last_error = str(exc)
                dispatch.attempt_count = attempt
                await self.db.commit()
                if attempt < retries:
                    await asyncio.sleep(2 ** (attempt - 1))

        dispatch.status = NotificationDispatchStatus.FAILED
        dispatch.error = last_error
        await self.db.commit()
        return False

    async def _schedule_summary(
        self,
        *,
        rule: NotificationRule,
        channel: NotificationChannel,
        bucket_start_epoch: int,
    ) -> None:
        """Запланировать summary-сообщение после завершения rate-limit окна."""
        eta = datetime.fromtimestamp(bucket_start_epoch, tz=UTC) + timedelta(
            seconds=rule.rate_limit_window_seconds
        )
        eta_naive = eta.replace(tzinfo=None)

        try:
            celery_app.send_task(
                "send_rate_limited_summary",
                kwargs={
                    "rule_id": rule.id,
                    "channel_id": channel.id,
                    "bucket_start_epoch": bucket_start_epoch,
                },
                eta=eta_naive,
            )
        except Exception:
            self.logger.exception("Не удалось запланировать summary уведомление")
            await self.send_rate_limited_summary(
                rule_id=rule.id,
                channel_id=channel.id,
                bucket_start_epoch=bucket_start_epoch,
            )

    async def _send_to_channel(
        self,
        *,
        channel: NotificationChannel,
        message: str,
        timeout_seconds: int,
    ) -> str | None:
        """Отправить сообщение в конкретный тип канала."""
        if channel.channel_type == NotificationChannelType.SLACK_WEBHOOK:
            return await self._send_to_slack(channel.destination, message, timeout_seconds)
        if channel.channel_type == NotificationChannelType.TELEGRAM:
            return await self._send_to_telegram(channel.destination, message, timeout_seconds)
        raise RuntimeError(f"Unsupported channel type: {channel.channel_type}")

    async def _send_to_slack(
        self, destination: str, message: str, timeout_seconds: int
    ) -> str | None:
        """Отправить сообщение в Slack Webhook."""
        webhook_url = self._resolve_slack_webhook(destination)
        payload = {"text": message}
        timeout = aiohttp.ClientTimeout(total=timeout_seconds)

        async with aiohttp.ClientSession(timeout=timeout) as session, session.post(
            webhook_url, json=payload
        ) as response:
            text = await response.text()
            if response.status >= 400:
                raise RuntimeError(
                    f"Slack webhook error: status={response.status}, body={text[:300]}"
                )
        return None

    async def _send_to_telegram(
        self, destination: str, message: str, timeout_seconds: int
    ) -> str | None:
        """Отправить сообщение через Telegram Bot API."""
        token = settings.NOTIFY_TELEGRAM_BOT_TOKEN
        if not token:
            raise RuntimeError("NOTIFY_TELEGRAM_BOT_TOKEN is not configured")

        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {"chat_id": destination, "text": message}
        timeout = aiohttp.ClientTimeout(total=timeout_seconds)

        async with aiohttp.ClientSession(timeout=timeout) as session, session.post(
            url, json=payload
        ) as response:
            data = await response.json(content_type=None)
            if response.status >= 400:
                raise RuntimeError(
                    f"Telegram API error: status={response.status}, body={json.dumps(data)[:300]}"
                )
            if not data.get("ok"):
                raise RuntimeError(f"Telegram API returned ok=false: {json.dumps(data)[:300]}")
            message_id = data.get("result", {}).get("message_id")
            return str(message_id) if message_id is not None else None

    @staticmethod
    def _resolve_slack_webhook(destination: str) -> str:
        """Разрешить destination в URL Slack webhook (alias или прямой URL)."""
        if destination.startswith("http://") or destination.startswith("https://"):
            return destination

        try:
            parsed = json.loads(settings.NOTIFY_SLACK_WEBHOOKS_JSON or "{}")
        except json.JSONDecodeError as exc:
            raise RuntimeError("NOTIFY_SLACK_WEBHOOKS_JSON is invalid JSON") from exc

        if not isinstance(parsed, dict):
            raise RuntimeError("NOTIFY_SLACK_WEBHOOKS_JSON must be an object map")

        webhook = parsed.get(destination)
        if not webhook or not isinstance(webhook, str):
            raise RuntimeError(f"Slack webhook alias '{destination}' not found")

        return webhook

    @staticmethod
    def _should_skip_delivery_error_loop(*, event: NotificationEvent, channel_id: str) -> bool:
        """Проверить anti-loop условие для DELIVERY_ERROR.

        Если ошибка доставки уже относится к этому же каналу, повторно отправлять
        в него не нужно.
        """
        failed_channel_id = str((event.payload or {}).get("failed_channel_id") or "")
        return (
            event.event_type == NotificationEventType.DELIVERY_ERROR
            and bool(failed_channel_id)
            and failed_channel_id == channel_id
        )
