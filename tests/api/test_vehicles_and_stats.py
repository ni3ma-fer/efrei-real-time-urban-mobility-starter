"""Endpoints véhicules, KPI, répartitions, historique et référentiels."""
import pytest

from tests.api.conftest import FakeStore, build_client


def test_kpis_full_fleet(client):
    body = client.get("/api/kpis").json()
    assert body["total_vehicles"] == 6
    assert body["available_vehicles"] == 4
    assert body["critical_vehicles"] == 2
    assert body["disabled_vehicles"] == 1
    assert body["reserved_vehicles"] == 1
    assert body["avg_range_km"] == 32.3  # (5+9+15+25+40+100)/6
    assert body["last_ingestion_at"].startswith("2026-12-04T09:30")


def test_kpis_follow_filters(client):
    body = client.get("/api/kpis", params={"available": "true", "min_battery": 30}).json()
    assert body["total_vehicles"] == 2


@pytest.mark.parametrize(
    ("params", "detail"),
    [
        ({"min_battery": 60, "max_battery": 10}, "min_battery"),
        ({"min_range_km": 50, "max_range_km": 10}, "min_range_km"),
        ({"battery_level": "red"}, "battery_level"),
        ({"status": "lost"}, "status"),
    ],
)
def test_invalid_filters_return_422(client, params, detail):
    response = client.get("/api/kpis", params=params)
    assert response.status_code == 422
    assert detail in response.json()["detail"]


def test_out_of_range_query_is_rejected(client):
    assert client.get("/api/vehicles", params={"min_battery": 150}).status_code == 422


def test_list_vehicles_with_filters_and_pagination(client):
    body = client.get("/api/vehicles", params={"battery_level": ["low", "ok"], "limit": 2, "offset": 1}).json()
    assert body["total"] == 4
    assert [v["bike_id"] for v in body["items"]] == ["low-2", "ok-1"]
    assert body["items"][0]["status"] == "disabled"


def test_list_vehicles_by_type_and_status(client):
    body = client.get("/api/vehicles", params={"vehicle_type": "dott_scooter"}).json()
    assert [v["bike_id"] for v in body["items"]] == ["ok-2"]
    body = client.get("/api/vehicles", params={"status": "reserved"}).json()
    assert [v["bike_id"] for v in body["items"]] == ["crit-2"]


def test_critical_vehicles_sorted_by_battery(client):
    body = client.get("/api/vehicles/critical").json()
    assert body["total"] == 2
    assert [v["battery_pct"] for v in body["items"]] == [10.0, 19.0]


def test_vehicle_detail_without_cassandra(client):
    body = client.get("/api/vehicles/ok-1").json()
    assert body["battery_level"] == "ok"
    assert body["history"] == []
    assert body["history_available"] is False


def test_vehicle_detail_with_history(client_with_cassandra):
    body = client_with_cassandra.get("/api/vehicles/ok-1", params={"history_limit": 2}).json()
    assert body["history_available"] is True
    assert len(body["history"]) == 2


def test_vehicle_detail_when_history_read_fails(loaded_repository, settings):
    with build_client(loaded_repository, settings, store=FakeStore(fail=True)) as client:
        body = client.get("/api/vehicles/ok-1").json()
    assert body["history_available"] is False


def test_vehicle_not_found(client):
    response = client.get("/api/vehicles/ghost")
    assert response.status_code == 404
    assert "ghost" in response.json()["detail"]


def test_battery_distribution(client):
    body = client.get("/api/stats/battery").json()
    levels = {item["level"]: item["count"] for item in body["levels"]}
    assert levels == {"critical": 2, "low": 2, "ok": 2, "unknown": 0}
    assert sum(b["count"] for b in body["buckets"]) == 6


def test_range_distribution_with_filter(client):
    body = client.get("/api/stats/range", params={"max_battery": 19}).json()
    counts = {b["label"]: b["count"] for b in body["buckets"]}
    assert counts["0-10 km"] == 2


def test_status_distribution(client):
    body = client.get("/api/stats/status").json()
    assert {item["status"]: item["count"] for item in body} == {"available": 4, "reserved": 1, "disabled": 1}


def test_fleet_history_from_postgres(client):
    body = client.get("/api/history/fleet", params={"start": "2026-12-04T00:00:00Z",
                                                    "end": "2026-12-04T23:00:00Z"}).json()
    assert body["source"] == "postgres"
    assert len(body["points"]) == 2
    assert body["points"][-1]["temperature_c"] == 5.7


def test_fleet_history_naive_dates_are_utc(client):
    body = client.get("/api/history/fleet", params={"start": "2026-12-04T09:00:00",
                                                    "end": "2026-12-04T10:00:00"}).json()
    assert len(body["points"]) == 1


def test_fleet_history_from_cassandra(client_with_cassandra):
    body = client_with_cassandra.get("/api/history/fleet", params={"source": "cassandra"}).json()
    assert body["source"] == "cassandra"
    assert body["points"][0]["critical_vehicles"] == 2


def test_fleet_history_cassandra_unavailable(client):
    response = client.get("/api/history/fleet", params={"source": "cassandra"})
    assert response.status_code == 503


@pytest.mark.parametrize(
    "params",
    [
        {"start": "2026-12-05T00:00:00Z", "end": "2026-12-04T00:00:00Z"},
        {"start": "2026-10-01T00:00:00Z", "end": "2026-12-04T00:00:00Z"},
        {"source": "mongodb"},
    ],
)
def test_fleet_history_invalid_period(client, params):
    assert client.get("/api/history/fleet", params=params).status_code == 422


def test_vehicle_types(client):
    assert client.get("/api/vehicle-types").json()[0]["vehicle_type_id"] == "dott_bicycle"


def test_weather_not_found_then_found(client, loaded_repository):
    assert client.get("/api/weather/current").status_code == 404
    from tests.factories import SNAPSHOT_TS

    loaded_repository.upsert_weather({"observed_at": SNAPSHOT_TS, "temperature_c": 5.7, "humidity_pct": 94.0,
                                      "precipitation_mm": 0.0, "wind_speed_kmh": 4.3}, SNAPSHOT_TS)
    assert client.get("/api/weather/current").json()["temperature_c"] == 5.7


def test_ingestions(client):
    runs = client.get("/api/ingestions", params={"limit": 5}).json()
    assert runs[0]["status"] == "success"
    assert client.get("/api/ingestions/latest").json()["vehicles_loaded"] == 6


def test_latest_ingestion_not_found(repository, settings):
    with build_client(repository, settings) as client:
        assert client.get("/api/ingestions/latest").status_code == 404
