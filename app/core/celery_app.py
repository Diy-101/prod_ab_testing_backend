from celery import Celery
from celery.schedules import crontab

from app.core.config import settings
from app.utils.logging_utils import configure_logging

configure_logging()

celery_app = Celery(
    "ab_platform",
    broker=str(settings.REDIS_URL),
    backend=str(settings.REDIS_URL),
    include=["app.tasks.guardrails", "app.tasks.notifications"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
)

celery_app.conf.beat_schedule = {
    "check-guardrails-every-10-minutes": {
        "task": "check_all_guardrails",
        "schedule": crontab(minute="*/10"),
    },
}
