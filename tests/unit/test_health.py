from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_ready_endpoint() -> None:
    response = client.get("/ready")
    # В тестовой среде критичные зависимости могут быть недоступны
    assert response.status_code in (200, 503)
    if response.status_code == 200:
        assert response.json() == {"status": "ready"}
    else:
        assert response.json().get("status") == "not_ready"
