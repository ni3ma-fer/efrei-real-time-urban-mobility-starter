"""Client de test FastAPI alimenté par un snapshot contrôlé."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from mobility.api.main import create_app
from mobility.domain.kpis import compute_fleet_kpis
from mobility.etl.transform import transform_vehicles
from tests.factories import SNAPSHOT_TS


class FakeStore:
    """CassandraStore minimal pour l'API."""

    def __init__(self, fail=False):
        self.fail = fail

    def vehicle_history(self, bike_id, limit):
        if self.fail:
            raise RuntimeError("ReadTimeout")
        return [{"snapshot_ts": SNAPSHOT_TS - timedelta(minutes=5 * i), "battery_pct": 50.0 + i,
                 "range_km": 30.0, "lat": 48.85, "lon": 2.35, "status": "available", "battery_level": "ok"}
                for i in range(min(limit, 3))]

    def fleet_history(self, start, end):
        return [{"snapshot_ts": SNAPSHOT_TS, "total_vehicles": 6, "available_vehicles": 4,
                 "critical_vehicles": 2, "avg_battery_pct": 45.0}]

    def node_status(self):
        return [{"address": "10.42.0.10", "datacenter": "datacenter1", "rack": "rack1", "is_up": True},
                {"address": "10.42.0.11", "datacenter": "datacenter1", "rack": "rack1", "is_up": False}]

    def close(self):
        pass


@pytest.fixture
def loaded_repository(repository, raw_vehicles):
    df, _ = transform_vehicles(raw_vehicles, SNAPSHOT_TS)
    rows = df.to_dict("records")
    repository.replace_current_vehicles(rows)
    repository.upsert_vehicle_types([{"vehicle_type_id": "dott_bicycle", "form_factor": "bicycle",
                                      "propulsion_type": "electric_assist", "max_range_km": 100.0}], SNAPSHOT_TS)
    kpis = compute_fleet_kpis(rows)
    repository.insert_fleet_snapshot(SNAPSHOT_TS - timedelta(hours=1), kpis, None)
    repository.insert_fleet_snapshot(SNAPSHOT_TS, kpis, {"temperature_c": 5.7})
    run_id = repository.start_run(SNAPSHOT_TS)
    repository.finish_run(run_id, status="success", snapshot_ts=SNAPSHOT_TS, vehicles_loaded=len(rows))
    return repository


def build_client(repository, settings, store=None, connect_error=False):
    connect = None
    if store is not None or connect_error:
        def connect():
            if connect_error:
                raise ConnectionError("no host available")
            return store
    app = create_app(repository=repository, cassandra_connect=connect, settings=settings)
    return TestClient(app)


@pytest.fixture
def client(loaded_repository, settings):
    with build_client(loaded_repository, settings) as test_client:
        yield test_client


@pytest.fixture
def client_with_cassandra(loaded_repository, settings):
    with build_client(loaded_repository, settings, store=FakeStore()) as test_client:
        yield test_client
