"""Dépôt PostgreSQL (exécuté sur SQLite en mémoire : mêmes requêtes SQLAlchemy)."""
from datetime import timedelta, timezone

from mobility.domain.kpis import compute_fleet_kpis
from mobility.etl.transform import transform_vehicles
from mobility.storage.postgres import VehicleFilters
from tests.factories import SNAPSHOT_TS


def _load(repository, raw_vehicles, ts=SNAPSHOT_TS):
    df, _ = transform_vehicles(raw_vehicles, ts)
    rows = df.to_dict("records")
    repository.replace_current_vehicles(rows)
    return rows


def test_ping(repository):
    assert repository.ping() is True


def test_replace_current_vehicles_replaces_previous_snapshot(repository, raw_vehicles):
    _load(repository, raw_vehicles)
    assert repository.count_vehicles() == 6
    _load(repository, raw_vehicles[:2])
    assert repository.count_vehicles() == 2
    assert repository.replace_current_vehicles([]) == 0
    assert repository.count_vehicles() == 0


def test_filters(repository, raw_vehicles):
    _load(repository, raw_vehicles)

    def ids(**kwargs):
        return [v["bike_id"] for v in repository.list_vehicles(VehicleFilters(**kwargs))]

    assert ids(max_battery=19.9) == ["crit-1", "crit-2"]
    assert ids(min_battery=40) == ["ok-1", "ok-2"]
    assert ids(min_range_km=20, max_range_km=40) == ["low-2", "ok-1"]
    assert ids(available=False) == ["crit-2", "low-2"]
    assert ids(available=True, battery_levels=("critical",)) == ["crit-1"]
    assert ids(vehicle_types=("dott_scooter",)) == ["ok-2"]
    assert ids(statuses=("disabled", "reserved")) == ["crit-2", "low-2"]
    assert repository.count_vehicles(VehicleFilters(battery_levels=("low",))) == 2


def test_pagination(repository, raw_vehicles):
    _load(repository, raw_vehicles)
    page = repository.list_vehicles(limit=2, offset=2)
    assert [v["bike_id"] for v in page] == ["low-1", "low-2"]


def test_get_vehicle_returns_utc_datetimes(repository, raw_vehicles):
    _load(repository, raw_vehicles)
    vehicle = repository.get_vehicle("ok-1")
    assert vehicle["battery_pct"] == 40.0
    assert vehicle["snapshot_ts"].tzinfo is not None
    assert repository.get_vehicle("missing") is None


def test_vehicle_types_upsert(repository):
    repository.upsert_vehicle_types([{"vehicle_type_id": "t1", "form_factor": "bicycle",
                                      "propulsion_type": "electric", "max_range_km": 80.0}], SNAPSHOT_TS)
    repository.upsert_vehicle_types([{"vehicle_type_id": "t1", "form_factor": "bicycle",
                                      "propulsion_type": "electric", "max_range_km": 100.0}], SNAPSHOT_TS)
    types = repository.list_vehicle_types()
    assert len(types) == 1 and types[0]["max_range_km"] == 100.0


def test_fleet_history_is_chronological_and_bounded(repository, raw_vehicles):
    kpis = compute_fleet_kpis(transform_vehicles(raw_vehicles, SNAPSHOT_TS)[0].to_dict("records"))
    for hours in range(5):
        repository.insert_fleet_snapshot(SNAPSHOT_TS - timedelta(hours=hours), kpis,
                                         {"temperature_c": 4.0 + hours})
    # Un snapshot réinséré au même instant est mis à jour (upsert), pas dupliqué.
    repository.insert_fleet_snapshot(SNAPSHOT_TS, kpis, None)

    history = repository.fleet_history()
    assert [p["snapshot_ts"] for p in history] == sorted(p["snapshot_ts"] for p in history)
    assert len(history) == 5
    assert history[-1]["temperature_c"] is None
    assert history[-1]["critical_vehicles"] == 2

    window = repository.fleet_history(start=SNAPSHOT_TS - timedelta(hours=2), end=SNAPSHOT_TS - timedelta(hours=1))
    assert len(window) == 2
    assert len(repository.fleet_history(limit=3)) == 3


def test_weather(repository):
    assert repository.latest_weather() is None
    obs = {"observed_at": SNAPSHOT_TS, "temperature_c": 5.7, "humidity_pct": 94.0,
           "precipitation_mm": 0.0, "wind_speed_kmh": 4.3}
    repository.upsert_weather(obs, SNAPSHOT_TS)
    repository.upsert_weather({**obs, "temperature_c": 6.0}, SNAPSHOT_TS)
    assert repository.latest_weather()["temperature_c"] == 6.0


def test_ingestion_runs(repository):
    assert repository.latest_run() is None
    first = repository.start_run(SNAPSHOT_TS)
    repository.finish_run(first, status="success", snapshot_ts=SNAPSHOT_TS, vehicles_loaded=10)
    second = repository.start_run(SNAPSHOT_TS + timedelta(minutes=5))
    repository.finish_run(second, status="failed", error_message="Dott indisponible")

    assert repository.latest_run()["status"] == "failed"
    latest_ok = repository.latest_run(successful_only=True)
    assert latest_ok["id"] == first
    assert latest_ok["snapshot_ts"] == SNAPSHOT_TS.replace(tzinfo=timezone.utc)
    assert [r["id"] for r in repository.list_runs()] == [second, first]


def test_from_url_creates_engine():
    from mobility.storage.postgres import PostgresRepository

    repo = PostgresRepository.from_url("sqlite://")
    repo.create_schema()
    assert repo.ping()
