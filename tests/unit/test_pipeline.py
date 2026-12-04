"""Orchestration ETL : chargement des deux stockages et gestion des pannes."""
from datetime import datetime, timezone

from mobility.etl.extract import ExtractionError, RawSnapshot
from mobility.etl.pipeline import run_once
from tests.factories import SNAPSHOT_TS


class StubExtractor:
    def __init__(self, snapshot=None, error=None):
        self.snapshot = snapshot
        self.error = error

    def extract(self):
        if self.error:
            raise self.error
        return self.snapshot


class RecordingCassandra:
    def __init__(self, fail=False):
        self.fail = fail
        self.vehicle_rows = []
        self.fleet = []

    def write_vehicle_snapshots(self, rows):
        if self.fail:
            raise RuntimeError("Unavailable: 2 replicas required, 1 alive")
        self.vehicle_rows.extend(rows)
        return len(rows)

    def write_fleet_snapshot(self, snapshot_ts, kpis, weather):
        self.fleet.append((snapshot_ts, kpis, weather))


def _snapshot(raw_vehicles, weather=True):
    return RawSnapshot(
        fetched_at=SNAPSHOT_TS,
        vehicles=raw_vehicles,
        feed_last_updated=int(SNAPSHOT_TS.timestamp()),
        vehicle_types=[{"vehicle_type_id": "dott_bicycle", "max_range_meters": 100000}],
        weather={"time": "2026-12-04T10:15", "temperature_2m": 5.7} if weather else None,
    )


def _ticker():
    values = iter([0.0, 2.5])
    return lambda: next(values)


def test_successful_run_loads_postgres_and_cassandra(repository, raw_vehicles):
    cassandra = RecordingCassandra()
    result = run_once(StubExtractor(_snapshot(raw_vehicles)), repository, cassandra,
                      clock=lambda: SNAPSHOT_TS, timer=_ticker())

    assert result.status == "success"
    assert result.cassandra_rows == 6
    assert result.duration_seconds == 2.5
    assert repository.count_vehicles() == 6
    assert repository.list_vehicle_types()[0]["max_range_km"] == 100.0
    assert repository.latest_weather()["temperature_c"] == 5.7
    assert repository.fleet_history()[-1]["critical_vehicles"] == 2
    assert cassandra.fleet[0][1]["total_vehicles"] == 6

    run = repository.latest_run()
    assert run["status"] == "success"
    assert run["vehicles_loaded"] == 6
    assert run["feed_last_updated"] == SNAPSHOT_TS
    assert run["error_message"] is None


def test_cassandra_failure_marks_run_partial_but_keeps_postgres(repository, raw_vehicles):
    result = run_once(StubExtractor(_snapshot(raw_vehicles, weather=False)), repository,
                      RecordingCassandra(fail=True), clock=lambda: SNAPSHOT_TS)
    assert result.status == "partial"
    assert repository.count_vehicles() == 6
    assert "Cassandra" in repository.latest_run()["error_message"]
    assert repository.latest_weather() is None


def test_run_without_cassandra(repository, raw_vehicles):
    result = run_once(StubExtractor(_snapshot(raw_vehicles)), repository, None, clock=lambda: SNAPSHOT_TS)
    assert result.status == "success"
    assert result.cassandra_rows == 0


def test_extraction_failure_is_recorded_and_keeps_previous_state(repository, raw_vehicles):
    run_once(StubExtractor(_snapshot(raw_vehicles)), repository, None, clock=lambda: SNAPSHOT_TS)
    later = datetime(2026, 12, 4, 9, 35, tzinfo=timezone.utc)

    result = run_once(StubExtractor(error=ExtractionError("Dott HTTP 503")), repository, None,
                      clock=lambda: later)

    assert result.status == "failed"
    run = repository.latest_run()
    assert run["status"] == "failed"
    assert run["snapshot_ts"] is None
    assert "503" in run["error_message"]
    # L'état courant du snapshot précédent reste servi au dashboard.
    assert repository.count_vehicles() == 6
    assert repository.latest_run(successful_only=True)["snapshot_ts"] == SNAPSHOT_TS
