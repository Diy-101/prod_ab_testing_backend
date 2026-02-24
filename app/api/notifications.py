"""API управления notification-платформой."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.dependencies import require_role
from app.models.notification_dispatch import NotificationDispatchStatus
from app.models.notification_event import NotificationEventType
from app.models.notification_rule import NotificationRule
from app.models.user import User, UserRole
from app.schemas.notification import (
    NotificationChannelCreate,
    NotificationChannelResponse,
    NotificationChannelUpdate,
    NotificationHistoryItem,
    NotificationHistoryResponse,
    NotificationRuleCreate,
    NotificationRuleResponse,
    NotificationRuleUpdate,
)
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


def get_notification_service(db: AsyncSession = Depends(get_db)) -> NotificationService:
    """Создать сервис уведомлений для текущего запроса."""
    return NotificationService(db)


@router.post("/channels", response_model=NotificationChannelResponse, status_code=201)
async def create_channel(
    data: NotificationChannelCreate,
    current_user: User = Depends(require_role(UserRole.ADMIN)),
    service: NotificationService = Depends(get_notification_service),
):
    """Создать канал уведомлений (ADMIN)."""
    return await service.create_channel(data, user_id=current_user.id)


@router.get("/channels", response_model=list[NotificationChannelResponse])
async def list_channels(
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: NotificationService = Depends(get_notification_service),
):
    """Получить список каналов уведомлений (только ADMIN)."""
    return await service.list_channels()


@router.put("/channels/{channel_id}", response_model=NotificationChannelResponse)
async def update_channel(
    channel_id: str,
    data: NotificationChannelUpdate,
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: NotificationService = Depends(get_notification_service),
):
    """Обновить канал уведомлений (только ADMIN)."""
    return await service.update_channel(channel_id, data)


@router.delete("/channels/{channel_id}", status_code=204)
async def delete_channel(
    channel_id: str,
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: NotificationService = Depends(get_notification_service),
):
    """Удалить канал уведомлений (только ADMIN)."""
    await service.delete_channel(channel_id)


@router.post("/rules", response_model=NotificationRuleResponse, status_code=201)
async def create_rule(
    data: NotificationRuleCreate,
    current_user: User = Depends(require_role(UserRole.ADMIN)),
    service: NotificationService = Depends(get_notification_service),
):
    """Создать правило уведомлений (только ADMIN)."""
    rule = await service.create_rule(data, user_id=current_user.id)
    return _build_rule_response(rule)


@router.get("/rules", response_model=list[NotificationRuleResponse])
async def list_rules(
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: NotificationService = Depends(get_notification_service),
):
    """Получить список правил уведомлений (только ADMIN)."""
    rules = await service.list_rules()
    return [_build_rule_response(rule) for rule in rules]


@router.get("/rules/{rule_id}", response_model=NotificationRuleResponse)
async def get_rule(
    rule_id: str,
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: NotificationService = Depends(get_notification_service),
):
    """Получить правило уведомлений по идентификатору (только ADMIN)."""
    rule = await service.get_rule(rule_id)
    return _build_rule_response(rule)


@router.put("/rules/{rule_id}", response_model=NotificationRuleResponse)
async def update_rule(
    rule_id: str,
    data: NotificationRuleUpdate,
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: NotificationService = Depends(get_notification_service),
):
    """Обновить правило уведомлений (только ADMIN)."""
    rule = await service.update_rule(rule_id, data)
    return _build_rule_response(rule)


@router.delete("/rules/{rule_id}", status_code=204)
async def delete_rule(
    rule_id: str,
    _: User = Depends(require_role(UserRole.ADMIN)),
    service: NotificationService = Depends(get_notification_service),
):
    """Удалить правило уведомлений (только ADMIN)."""
    await service.delete_rule(rule_id)


@router.get("/history", response_model=NotificationHistoryResponse)
async def get_history(
    status: NotificationDispatchStatus | None = Query(None),
    event_type: NotificationEventType | None = Query(None),
    experiment_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_role(UserRole.VIEWER)),
    service: NotificationService = Depends(get_notification_service),
):
    """Вернуть историю отправок/подавлений уведомлений (VIEWER+)."""
    rows = await service.list_history(
        status=status,
        event_type=event_type,
        experiment_id=experiment_id,
        limit=limit,
        offset=offset,
    )

    items: list[NotificationHistoryItem] = []
    for dispatch, event in rows:
        items.append(
            NotificationHistoryItem(
                id=dispatch.id,
                event_id=dispatch.event_id,
                rule_id=dispatch.rule_id,
                channel_id=dispatch.channel_id,
                status=dispatch.status,
                attempt_count=dispatch.attempt_count,
                provider_message_id=dispatch.provider_message_id,
                error=dispatch.error,
                message=dispatch.message,
                dedup_key=dispatch.dedup_key,
                created_at=dispatch.created_at,
                sent_at=dispatch.sent_at,
                event_type=event.event_type if event else None,
                severity=event.severity if event else None,
                experiment_id=event.experiment_id if event else None,
            )
        )

    return NotificationHistoryResponse(items=items)


def _build_rule_response(rule: NotificationRule) -> NotificationRuleResponse:
    """Собрать API-представление правила из ORM-модели."""
    return NotificationRuleResponse(
        id=rule.id,
        name=rule.name,
        is_active=rule.is_active,
        source_type=rule.source_type,
        source_value=rule.source_value,
        event_types=rule.event_types,
        severities=rule.severities,
        metric_names=rule.metric_names,
        environments=rule.environments,
        active_from_hour_utc=rule.active_from_hour_utc,
        active_to_hour_utc=rule.active_to_hour_utc,
        dedup_window_seconds=rule.dedup_window_seconds,
        rate_limit_count=rule.rate_limit_count,
        rate_limit_window_seconds=rule.rate_limit_window_seconds,
        grouping_enabled=rule.grouping_enabled,
        message_template=rule.message_template,
        created_by_id=rule.created_by_id,
        channel_ids=[channel.id for channel in rule.channels],
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )
