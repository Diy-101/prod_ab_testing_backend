from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime

from app.core.redis import get_redis
from app.models.notification_channel import NotificationChannel
from app.models.notification_dispatch import NotificationDispatchStatus
from app.models.notification_event import NotificationEvent
from app.models.notification_rule import NotificationRule


@dataclass
class NoiseOutcome:
    """Результат проверки шумоподавления для одного события."""

    status: NotificationDispatchStatus | None
    dedup_key: str | None
    bucket_start: datetime | None
    should_schedule_summary: bool


class NotificationNoiseControl:
    """Шумоподавление уведомлений: dedup, rate-limit и группировка."""

    async def evaluate(
        self,
        *,
        rule: NotificationRule,
        channel: NotificationChannel,
        event: NotificationEvent,
    ) -> NoiseOutcome:
        """Рассчитать действие шумоподавления для события.

        Args:
            rule: Правило уведомлений.
            channel: Канал доставки.
            event: Событие уведомления.

        Returns:
            Решение по отправке/подавлению события.
        """
        dedup_key = self._build_dedup_key(rule=rule, channel=channel, event=event)

        if rule.dedup_window_seconds > 0:
            redis = await get_redis()
            is_new = await redis.set(
                f"notify:dedup:{dedup_key}",
                "1",
                nx=True,
                ex=rule.dedup_window_seconds,
            )
            if not is_new:
                return NoiseOutcome(
                    status=NotificationDispatchStatus.DROPPED_DEDUP,
                    dedup_key=dedup_key,
                    bucket_start=None,
                    should_schedule_summary=False,
                )

        if rule.rate_limit_count <= 0:
            return NoiseOutcome(
                status=None,
                dedup_key=dedup_key,
                bucket_start=None,
                should_schedule_summary=False,
            )

        window_seconds = max(1, rule.rate_limit_window_seconds)
        bucket_start_epoch = self._bucket_start_epoch(event.occurred_at, window_seconds)
        bucket_start = datetime.utcfromtimestamp(bucket_start_epoch)

        redis = await get_redis()
        rate_key = self._rate_key(rule.id, channel.id, bucket_start_epoch)
        current = await redis.incr(rate_key)
        if current == 1:
            await redis.expire(rate_key, window_seconds + 120)

        if current <= rule.rate_limit_count:
            return NoiseOutcome(
                status=None,
                dedup_key=dedup_key,
                bucket_start=bucket_start,
                should_schedule_summary=False,
            )

        should_schedule = False
        if rule.grouping_enabled:
            suppressed_key = self._suppressed_key(rule.id, channel.id, bucket_start_epoch)
            suppressed = await redis.incr(suppressed_key)
            if suppressed == 1:
                await redis.expire(suppressed_key, window_seconds + 120)

            summary_key = self._summary_scheduled_key(rule.id, channel.id, bucket_start_epoch)
            should_schedule = bool(
                await redis.set(summary_key, "1", nx=True, ex=window_seconds + 120)
            )

        return NoiseOutcome(
            status=NotificationDispatchStatus.DROPPED_RATE_LIMIT,
            dedup_key=dedup_key,
            bucket_start=bucket_start,
            should_schedule_summary=should_schedule,
        )

    async def pop_suppressed_count(
        self,
        *,
        rule_id: str,
        channel_id: str,
        bucket_start_epoch: int,
    ) -> int:
        """Забрать и обнулить счетчик подавленных событий для summary."""
        redis = await get_redis()
        suppressed_key = self._suppressed_key(rule_id, channel_id, bucket_start_epoch)
        raw = await redis.get(suppressed_key)
        await redis.delete(suppressed_key)
        await redis.delete(self._summary_scheduled_key(rule_id, channel_id, bucket_start_epoch))
        if raw is None:
            return 0
        try:
            return int(raw)
        except ValueError:
            return 0

    @staticmethod
    def _build_dedup_key(
        *,
        rule: NotificationRule,
        channel: NotificationChannel,
        event: NotificationEvent,
    ) -> str:
        """Построить стабильный ключ дедупликации."""
        source = event.experiment_id or event.flag_key or event.owner_id or "-"
        raw = (
            f"{rule.id}|{channel.id}|{event.event_type.value}|{event.severity.value}|"
            f"{source}|{event.metric_name or '-'}"
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def _bucket_start_epoch(occurred_at: datetime, window_seconds: int) -> int:
        """Вычислить начало rate-limit окна."""
        event_epoch = int(occurred_at.timestamp())
        return (event_epoch // window_seconds) * window_seconds

    @staticmethod
    def _rate_key(rule_id: str, channel_id: str, bucket_start_epoch: int) -> str:
        return f"notify:rate:{rule_id}:{channel_id}:{bucket_start_epoch}"

    @staticmethod
    def _suppressed_key(rule_id: str, channel_id: str, bucket_start_epoch: int) -> str:
        return f"notify:suppressed:{rule_id}:{channel_id}:{bucket_start_epoch}"

    @staticmethod
    def _summary_scheduled_key(rule_id: str, channel_id: str, bucket_start_epoch: int) -> str:
        return f"notify:summary-scheduled:{rule_id}:{channel_id}:{bucket_start_epoch}"
