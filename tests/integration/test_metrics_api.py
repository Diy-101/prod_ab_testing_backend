import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


async def test_create_and_get_metric(test_client: AsyncClient):
    data = {
        "name": "metric_test",
        "metric_type": "COUNT",
        "clickhouse_query_template": "SELECT 1 as value",
        "higher_is_bad": False,
        "requires_exposure": True,
        "use_first_exposure_only": False,
        "event_type_filter": ["conversion"],
    }
    create_resp = await test_client.post("/api/v1/metrics", json=data)
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["name"] == "metric_test"
    metric_id = created["id"]

    get_resp = await test_client.get(f"/api/v1/metrics/{metric_id}")
    assert get_resp.status_code == 200
    fetched = get_resp.json()
    assert fetched["id"] == metric_id
    assert fetched["requires_exposure"] is True


async def test_list_metrics(test_client: AsyncClient):
    data = {
        "name": "metric_list",
        "metric_type": "COUNT",
        "clickhouse_query_template": "SELECT 1 as value",
        "higher_is_bad": False,
    }
    await test_client.post("/api/v1/metrics", json=data)
    list_resp = await test_client.get("/api/v1/metrics")
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert any(item["name"] == "metric_list" for item in items)


async def test_update_metric(test_client: AsyncClient):
    data = {
        "name": "metric_update",
        "metric_type": "COUNT",
        "clickhouse_query_template": "SELECT 1 as value",
        "higher_is_bad": False,
    }
    create_resp = await test_client.post("/api/v1/metrics", json=data)
    metric_id = create_resp.json()["id"]

    update_resp = await test_client.put(
        f"/api/v1/metrics/{metric_id}",
        json={"requires_exposure": True, "event_type_filter": ["purchase"]},
    )
    assert update_resp.status_code == 200
    updated = update_resp.json()
    assert updated["requires_exposure"] is True
    assert updated["event_type_filter"] == ["purchase"]


async def test_delete_metric(test_client: AsyncClient):
    data = {
        "name": "metric_delete",
        "metric_type": "COUNT",
        "clickhouse_query_template": "SELECT 1 as value",
        "higher_is_bad": False,
    }
    create_resp = await test_client.post("/api/v1/metrics", json=data)
    metric_id = create_resp.json()["id"]

    delete_resp = await test_client.delete(f"/api/v1/metrics/{metric_id}")
    assert delete_resp.status_code == 204

    get_resp = await test_client.get(f"/api/v1/metrics/{metric_id}")
    assert get_resp.status_code == 404


async def test_get_metric_not_found(test_client: AsyncClient):
    resp = await test_client.get("/api/v1/metrics/missing-id")
    assert resp.status_code == 404
