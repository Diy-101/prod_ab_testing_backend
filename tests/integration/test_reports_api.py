from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def test_get_experiment_report(test_client: AsyncClient):
    """Тест получения отчета по эксперименту."""
    from datetime import datetime

    from app.schemas.report import ExperimentReport

    # Настраиваем мок сервиса
    mock_service = AsyncMock()
    mock_report = {
        "experiment_id": "test-exp-id",
        "report_date": datetime.utcnow(),
        "context": {
            "window_start": None,
            "window_end": None,
            "aggregation_unit": "variant",
        },
        "total_exposures": 1000,
        "total_conversions": 100,
        "variant_stats": [],
    }

    # Чтобы pydantic мог проглотить, нам нужно вернуть модель в mock, но
    # router должен мочь его вернуть
    from app.api.reports import get_report_service

    mock_service.generate_report.return_value = ExperimentReport.model_validate(mock_report)

    # Для этого конкретного теста переопределяем зависимость именно в приложении,
    # с которым работает test_client.

    app: FastAPI = test_client._transport.app  # type: ignore
    app.dependency_overrides[get_report_service] = lambda: mock_service

    response = await test_client.get(
        "/api/v1/reports/experiments/test-exp-id?conversion_event_type=buy"
    )
    print(f"GET REPORTS: {response.text}")
    assert response.status_code == 200
    data = response.json()
    assert data["experiment_id"] == "test-exp-id"
    assert data["total_exposures"] == 1000

    # Очищаем переопределение
    app.dependency_overrides.pop(get_report_service, None)


async def test_finalize_experiment(test_client: AsyncClient):
    """Тест завершения эксперимента через Reports API."""
    from datetime import datetime

    from app.api.reports import get_report_service
    from app.schemas.report import ExperimentReport

    mock_service = AsyncMock()
    mock_report = {
        "experiment_id": "test-exp-id",
        "report_date": datetime.utcnow(),
        "context": {
            "window_start": None,
            "window_end": None,
            "aggregation_unit": "variant",
        },
        "total_exposures": 1500,
        "total_conversions": 150,
        "variant_stats": [],
    }
    mock_service.finalize_experiment.return_value = ExperimentReport.model_validate(mock_report)

    app: FastAPI = test_client._transport.app  # type: ignore
    app.dependency_overrides[get_report_service] = lambda: mock_service

    response = await test_client.post(
        "/api/v1/reports/experiments/test-exp-id/finalize",
        json={"resolution": "rollout", "reason": "Looks good"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["experiment_id"] == "test-exp-id"
    assert data["total_exposures"] == 1500

    # Очищаем переопределение
    app.dependency_overrides.pop(get_report_service, None)
