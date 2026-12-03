from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)
START = date.today() + timedelta(days=2)


def admin_headers() -> dict[str, str]:
    response = client.post("/api/admin/login", json={"username": "admin", "password": "admin"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_geo_suggest_piter() -> None:
    response = client.get("/api/geo/suggest?q=пит")
    assert response.status_code == 200
    assert response.json()["items"][0]["city_id"] == "ru_saint_petersburg"


def test_health_contains_llmops() -> None:
    simple = client.get("/health")
    assert simple.status_code == 200
    assert "llmops" not in simple.json()

    response = client.get("/api/admin/health", headers=admin_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "llmops" in body
    assert body["llmops"]["openrouter"]["probe_endpoint"] == "/api/llmops/openrouter/test"

    metrics = client.get("/api/admin/metrics-summary", headers=admin_headers())
    assert metrics.status_code == 200
    assert "agent_latency_ms" in metrics.json()


def test_trip_planning_happy_path() -> None:
    payload = {
        "cities": [{"city_id": "ru_moscow"}, {"city_id": "ru_kazan"}, {"city_id": "ru_saint_petersburg"}],
        "date_start": START.isoformat(),
        "date_end": (START + timedelta(days=10)).isoformat(),
        "stays": [{"city_id": "ru_kazan", "nights": 3}, {"city_id": "ru_saint_petersburg", "nights": 4}],
        "travelers_count": 2,
        "budget": {"amount": 120000, "currency": "RUB"},
        "preferences": {"transport_modes": ["avia", "train", "bus", "car", "taxi"], "ranking": "balanced", "max_transfers": 2},
    }
    created = client.post("/api/trips", json=payload)
    assert created.status_code == 200
    trip_id = created.json()["trip_id"]

    planned = client.post(f"/api/trips/{trip_id}/plan")
    assert planned.status_code == 200
    assert planned.json()["status"] == "completed"

    result = client.get(f"/api/trips/{trip_id}/results")
    assert result.status_code == 200
    body = result.json()
    assert len(body["segments"]) == 2
    assert body["transport_offers"]["seg_1"]
    first_stay = body["stay_offers"]["ru_kazan"][0]
    query = parse_qs(urlparse(first_stay["source_url"]).query)
    assert query["checkin"] == [(START + timedelta(days=1)).isoformat()]
    assert query["checkout"] == [(START + timedelta(days=4)).isoformat()]
    assert body["segments"][1]["date_window_start"] == (START + timedelta(days=4)).isoformat()
    assert body["budget_summary"]["stay_total"] == sum(offers[0]["price_amount"] for offers in body["stay_offers"].values())
    assert client.get(f"/api/trips/{trip_id}/events").json()["status"] == "completed"


def test_trip_allows_return_to_same_city() -> None:
    payload = {
        "cities": [{"city_id": "ru_moscow"}, {"city_id": "ru_kazan"}, {"city_id": "ru_moscow"}],
        "date_start": START.isoformat(),
        "date_end": (START + timedelta(days=8)).isoformat(),
        "stays": [{"city_id": "ru_moscow", "nights": 2}, {"city_id": "ru_kazan", "nights": 0}],
        "travelers_count": 1,
        "budget": {"amount": 120000, "currency": "RUB"},
        "preferences": {"transport_modes": ["avia", "train", "bus", "car", "taxi"], "ranking": "balanced", "max_transfers": 2},
    }
    created = client.post("/api/trips", json=payload)
    assert created.status_code == 200
    planned = client.post(f"/api/trips/{created.json()['trip_id']}/plan")
    assert planned.status_code == 200
    body = planned.json()["result"]
    assert [city["city_id"] for city in body["cities"]] == ["ru_moscow", "ru_kazan", "ru_moscow"]
    assert len(body["segments"]) == 2
    assert list(body["stay_offers"]) == ["ru_moscow"]
    assert body["segments"][1]["date_window_start"] == (START + timedelta(days=1)).isoformat()


def test_trip_validates_dates_and_idempotency() -> None:
    payload = {
        "cities": [{"city_id": "ru_moscow"}, {"city_id": "ru_kazan"}],
        "date_start": START.isoformat(),
        "date_end": (START + timedelta(days=2)).isoformat(),
        "budget": {"amount": 20000},
    }
    for bad in (
        {"date_end": START.isoformat()},
        {"stays": [{"city_id": "ru_kazan", "nights": 2}]},
        {"cities": [{"city_id": "ru_moscow"}] * 2},
        {"preferences": {"transport_modes": []}},
        {"budget": {"amount": 100, "currency": "USD"}},
    ):
        assert client.post("/api/trips", json=payload | bad).status_code == 422
    headers = {"Idempotency-Key": "trip-validation-test"}
    created = client.post("/api/trips", json=payload, headers=headers)
    assert created.status_code == 200
    trip_id = created.json()["trip_id"]
    assert client.post("/api/trips", json=payload, headers=headers).json()["trip_id"] == trip_id
    assert client.post("/api/trips", json=payload | {"travelers_count": 2}, headers=headers).status_code == 409
    assert client.get(f"/api/trips/{trip_id}/results").status_code == 409
    assert client.post(f"/api/trips/{trip_id}/plan", headers=headers).json()["status"] == "completed"


def test_timeout_returns_coherent_fallback(monkeypatch) -> None:
    import asyncio

    async def slow_plan(**kwargs):
        await asyncio.sleep(5)

    monkeypatch.setattr("app.main.plan_trip", slow_plan)
    monkeypatch.setenv("PLANNING_TIMEOUT_SECONDS", "0.01")
    response = client.post("/api/trips", json={
        "cities": [{"city_id": "ru_moscow"}, {"city_id": "ru_kazan"}],
        "date_start": START.isoformat(),
        "date_end": (START + timedelta(days=4)).isoformat(),
        "stays": [{"city_id": "ru_kazan", "nights": 1}],
        "budget": {"amount": 1000},
        "preferences": {"transport_modes": ["bus"], "ranking": "cheapest", "max_transfers": 0},
    })
    assert response.status_code == 200
    trip_id = response.json()["trip_id"]
    planned = client.post(f"/api/trips/{trip_id}/plan").json()
    assert planned["status"] == planned["result"]["status"] == "degraded"
    assert planned["result"]["budget_summary"]["unallocated"] < 0
    assert all(offer["mode"] == "bus" and offer["transfers"] == 0 for offer in planned["result"]["transport_offers"]["seg_1"])


def test_admin_requires_login_and_reports_unconfigured_llm() -> None:
    assert client.get("/api/admin/agent-logs").status_code == 403
    assert client.post("/api/admin/login", json={"username": "admin", "password": "неверно"}).status_code == 401
    headers = admin_headers()
    assert client.get("/api/admin/agent-logs", headers=headers).status_code == 200
    assert client.post("/api/llmops/openrouter/test", json={}, headers=headers).json()["status"] == "missing_key"
