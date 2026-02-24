from __future__ import annotations

from threading import Lock

# Глобальный lock нужен, чтобы инкременты были потокобезопасными.
_LOCK = Lock()

# Базовый набор runtime-метрик, которые отдаются через API.
_DEFAULT_METRICS: dict[str, int] = {
    "requests_total": 0,
    "errors_total": 0,
    "decisions_total": 0,
    "events_batches_total": 0,
    "events_accepted_total": 0,
    "reports_generated_total": 0,
    "report_finalizations_total": 0,
}

# Текущее состояние метрик в памяти процесса.
_METRICS: dict[str, int] = dict(_DEFAULT_METRICS)


def inc_runtime_metric(name: str, value: int = 1) -> None:
    """Увеличить счётчик метрики на заданное значение."""
    if value == 0:
        return

    increment = int(value)
    with _LOCK:
        current = int(_METRICS.get(name, 0))
        _METRICS[name] = current + increment


def get_runtime_metrics_snapshot() -> dict[str, int]:
    """Вернуть копию текущих метрик (чтобы внешний код не менял state напрямую)."""
    with _LOCK:
        return dict(_METRICS)
