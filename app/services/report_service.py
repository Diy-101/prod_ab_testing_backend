import logging
import re
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clickhouse import get_clickhouse
from app.core.exceptions import ApiHTTPException, ErrorCode
from app.models.metric import Metric
from app.models.notification_event import NotificationEventType, NotificationSeverity
from app.models.user import UserRole
from app.repositories.experiment import ExperimentRepository
from app.repositories.user import UserRepository
from app.schemas.report import (
    ExperimentReport,
    FinalizeExperimentRequest,
    MetricAttribution,
    MetricResult,
    MetricSeriesPoint,
    MetricVariantValue,
    ReportContext,
    VariantStats,
)
from app.services.notification_service import NotificationService
from app.utils.logging_utils import log_event


class ReportService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.logger = logging.getLogger(__name__)
        self.experiment_repo = ExperimentRepository(db)
        self.user_repo = UserRepository(db)
        self.notification_service = NotificationService(db)

    async def generate_report(
        self,
        experiment_id: str,
        conversion_event_type: str,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> ExperimentReport:
        log_event(
            self.logger,
            level=logging.INFO,
            event="report.generate_started",
            service="ab-api",
            experiment_id=experiment_id,
            conversion_event_type=conversion_event_type,
        )
        experiment = await self.experiment_repo.get_by_id(experiment_id)
        if not experiment:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.EXPERIMENT_NOT_FOUND,
                message=f"Experiment '{experiment_id}' not found",
            )

        if not experiment.current_version:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="У эксперимента отсутствует активная версия",
            )

        ch_client = await get_clickhouse()

        # Build where clause
        where_clauses = ["experiment_id = {exp_id}"]
        params = {"exp_id": experiment.id, "conv_type": conversion_event_type}

        if start_date:
            where_clauses.append("timestamp >= {start}")
            params["start"] = self._format_ch_datetime(start_date)
        if end_date:
            where_clauses.append("timestamp < {end}")
            params["end"] = self._format_ch_datetime(end_date)

        where_stmt = " AND ".join(where_clauses)

        query = f"""
            SELECT
                variant_id,
                uniqExactIf(subject_id, event_type = 'exposure') as exposures,
                uniqExactIf(subject_id, event_type = {{conv_type}}) as conversions
            FROM events FINAL
            WHERE {where_stmt}
            GROUP BY variant_id
        """
        query = self._normalize_query_placeholders(query)

        result = await ch_client.fetch(query, params=params)

        variant_stats = []
        total_exposures = 0
        total_conversions = 0

        for row in result:
            exp = row["exposures"]
            conv = row["conversions"]
            cr = (conv / exp) * 100 if exp > 0 else 0.0

            total_exposures += exp
            total_conversions += conv

            variant_stats.append(
                VariantStats(
                    variant_id=str(row["variant_id"]),
                    exposures=exp,
                    conversions=conv,
                    conversion_rate=cr,
                )
            )

        metrics = await self._calculate_metrics(
            experiment.current_version.target_metric,
            experiment.current_version.other_metrics,
            experiment_id,
            start_date,
            end_date,
        )

        report = ExperimentReport(
            experiment_id=experiment_id,
            report_date=datetime.utcnow(),
            context=ReportContext(
                window_start=start_date,
                window_end=end_date,
                aggregation_unit="variant",
            ),
            total_exposures=total_exposures,
            total_conversions=total_conversions,
            variant_stats=variant_stats,
            metrics=metrics,
        )
        log_event(
            self.logger,
            level=logging.INFO,
            event="report.generate_completed",
            service="ab-api",
            experiment_id=experiment_id,
            total_exposures=total_exposures,
            total_conversions=total_conversions,
            metrics_count=len(metrics),
            variants_count=len(variant_stats),
        )
        return report

    async def _calculate_metrics(
        self,
        target_metric: Metric,
        other_metrics: list[Metric],
        experiment_id: str,
        start_date: datetime | None,
        end_date: datetime | None,
    ) -> list[MetricResult]:
        metrics = [target_metric] + list(other_metrics or [])
        results: list[MetricResult] = []

        for metric in metrics:
            total_rows = await self._execute_metric_query(
                metric.clickhouse_query_template,
                experiment_id,
                start_date,
                end_date,
                include_bucket=False,
                requires_exposure=metric.requires_exposure,
                use_first_exposure_only=metric.use_first_exposure_only,
                event_type_filter=metric.event_type_filter,
            )
            series_rows = await self._execute_metric_query(
                metric.clickhouse_query_template,
                experiment_id,
                start_date,
                end_date,
                include_bucket=True,
                requires_exposure=metric.requires_exposure,
                use_first_exposure_only=metric.use_first_exposure_only,
                event_type_filter=metric.event_type_filter,
            )

            totals = self._aggregate_totals(total_rows)
            series = self._build_series(series_rows)

            if not totals and series:
                totals = self._aggregate_totals(series_rows)

            variant_values = [
                MetricVariantValue(
                    variant_id=variant_id,
                    users=values["users"],
                    events=values["events"],
                )
                for variant_id, values in totals.items()
            ]
            results.append(
                MetricResult(
                    metric_name=metric.name,
                    metric_type=metric.metric_type,  # type: ignore[arg-type]
                    higher_is_bad=metric.higher_is_bad,
                    attribution=MetricAttribution(
                        requires_exposure=metric.requires_exposure,
                        use_first_exposure_only=metric.use_first_exposure_only,
                        event_type_filter=metric.event_type_filter or [],
                    ),
                    variant_values=variant_values,
                    series=series,
                )
            )
        return results

    async def _execute_metric_query(
        self,
        query_template: str,
        experiment_id: str,
        start_date: datetime | None,
        end_date: datetime | None,
        include_bucket: bool,
        requires_exposure: bool,
        use_first_exposure_only: bool,
        event_type_filter: list[str] | None,
    ) -> list[dict[str, Any]]:
        params = {"exp_id": experiment_id}
        if self._has_placeholder(query_template, "start"):
            effective_start = start_date or datetime(1970, 1, 1, tzinfo=UTC)
            params["start"] = self._format_ch_datetime(effective_start)
        if self._has_placeholder(query_template, "end"):
            effective_end = end_date or datetime.now(UTC)
            params["end"] = self._format_ch_datetime(effective_end)

        ch_client = await get_clickhouse()
        query = self._prepare_metric_query(
            query_template,
            include_bucket,
            requires_exposure,
            use_first_exposure_only,
            event_type_filter or [],
        )
        query = self._normalize_query_placeholders(query)
        rows = await ch_client.fetch(query, params=params)
        return cast(list[dict[str, Any]], rows)

    @staticmethod
    def _format_ch_datetime(value: datetime) -> str:
        """Format datetime for ClickHouse DateTime columns (no fractional seconds)."""
        if value.tzinfo is not None:
            value = value.astimezone(UTC).replace(tzinfo=None)
        return value.replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _normalize_query_placeholders(query: str) -> str:
        """Support legacy pyformat placeholders in stored metric templates."""
        return re.sub(r"%\((\w+)\)s", r"{\1}", query)

    @staticmethod
    def _has_placeholder(query: str, name: str) -> bool:
        return f"%({name})s" in query or f"{{{name}}}" in query

    @staticmethod
    def _prepare_metric_query(
        query_template: str,
        include_bucket: bool,
        requires_exposure: bool,
        use_first_exposure_only: bool,
        event_type_filter: list[str],
    ) -> str:
        placeholder = "{{bucket}}"
        base_query = query_template
        if placeholder in base_query:
            if include_bucket:
                # SELECT part: inject bucket expression with alias.
                base_query = base_query.replace(placeholder, "toStartOfWeek(timestamp) as bucket,")
                # GROUP BY part: alias only (without "AS ..."), otherwise SQL becomes invalid.
                base_query = re.sub(
                    r"GROUP BY(\s+variant_id)\s+toStartOfWeek\(timestamp\)\s+as\s+bucket,",
                    r"GROUP BY\1, bucket",
                    base_query,
                    flags=re.IGNORECASE,
                )
            else:
                base_query = base_query.replace(placeholder, "")
                base_query = re.sub(
                    r"GROUP BY(\s+variant_id)\s*$",
                    r"GROUP BY\1",
                    base_query,
                    flags=re.IGNORECASE | re.MULTILINE,
                )
        conditions: list[str] = []
        if event_type_filter:
            quoted = ", ".join([f"'{t}'" for t in event_type_filter])
            conditions.append(f"event_type IN ({quoted})")
        if requires_exposure:
            conditions.append(
                "decision_id IN (SELECT decision_id FROM events "
                "WHERE event_type = 'exposure' AND experiment_id = {exp_id})"
            )
        if use_first_exposure_only:
            # Ограничиваем событиями после первого exposure для decision_id
            conditions.append(
                "timestamp >= (SELECT min(timestamp) FROM events "
                "WHERE event_type = 'exposure' AND decision_id = events.decision_id)"
            )
        if not conditions:
            return base_query.replace("{{conditions}}", "")

        cond_clause = " AND " + " AND ".join(conditions)
        if "{{conditions}}" in base_query:
            return base_query.replace("{{conditions}}", cond_clause)

        if "GROUP BY" in base_query:
            parts = base_query.rsplit("GROUP BY", 1)
            return f"{parts[0].rstrip()}{cond_clause}\nGROUP BY{parts[1]}"
        return f"{base_query}{cond_clause}"

    @staticmethod
    def _aggregate_totals(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
        totals: dict[str, dict[str, float]] = {}
        for row in rows:
            variant_id = str(row.get("variant_id"))
            users = float(row.get("user_value", 0))
            events = float(row.get("event_value", 0))
            totals.setdefault(variant_id, {"users": 0.0, "events": 0.0})
            totals[variant_id]["users"] += users
            totals[variant_id]["events"] += events
        return totals

    @staticmethod
    def _build_series(rows: list[dict[str, Any]]) -> list[MetricSeriesPoint]:
        series: list[MetricSeriesPoint] = []
        for row in rows:
            if "bucket" not in row or row["bucket"] is None:
                continue
            series.append(
                MetricSeriesPoint(
                    week_start=row["bucket"],
                    variant_id=str(row.get("variant_id")),
                    users=float(row.get("user_value", 0)),
                    events=float(row.get("event_value", 0)),
                )
            )
        return series

    async def finalize_experiment(
        self, experiment_id: str, request: FinalizeExperimentRequest, user_id: str
    ) -> ExperimentReport:
        user = await self.user_repo.get_by_id(user_id)
        if not user:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.USER_NOT_FOUND,
                message=f"Пользователь '{user_id}' не найден",
            )

        experiment = await self.experiment_repo.get_by_id(experiment_id)
        if not experiment:
            raise ApiHTTPException(
                status_code=404,
                code=ErrorCode.EXPERIMENT_NOT_FOUND,
                message=f"Experiment '{experiment_id}' not found",
            )

        from app.models.experiment import ExperimentResolution, ExperimentStatus

        if not experiment.current_version:
            raise ApiHTTPException(
                status_code=400,
                code=ErrorCode.BAD_REQUEST,
                message="У эксперимента отсутствует активная версия",
            )

        if experiment.created_by_id != user_id and user.role != UserRole.ADMIN:
            raise ApiHTTPException(
                status_code=403,
                code=ErrorCode.FORBIDDEN,
                message="У вас нет прав на завершение этого эксперимента",
            )

        # Обновляем статус и записываем причину в description (или отдельное поле, если нужно)
        experiment.current_version.status = ExperimentStatus.FINISHED
        experiment.current_version.finished_at = datetime.utcnow()
        resolution_map = {
            "rollout": ExperimentResolution.ROLLOUT_WINNER,
            "rollback": ExperimentResolution.ROLLBACK,
            "no_effect": ExperimentResolution.NO_EFFECT,
        }
        experiment.current_version.resolution = resolution_map.get(request.resolution)
        experiment.description = (
            f"{experiment.description or ''}\n\n[Finalized: {request.resolution}]\nReason: {request.reason}\nBy: {user_id}"
        ).strip()

        await self.experiment_repo.update(experiment)
        try:
            await self.notification_service.emit_event(
                event_type=NotificationEventType.EXPERIMENT_FINISHED,
                severity=NotificationSeverity.INFO,
                experiment_id=experiment.id,
                flag_key=experiment.flag_key,
                owner_id=experiment.created_by_id,
                payload={
                    "resolution": request.resolution,
                    "reason": request.reason,
                    "by_user_id": user_id,
                },
            )
        except Exception:
            log_event(
                self.logger,
                level=logging.ERROR,
                event="notification.emit_failed",
                service="ab-api",
                experiment_id=experiment.id,
                exc_info=True,
            )

        # Генерируем финальный отчет
        return await self.generate_report(experiment_id, "conversion")
