"""Stockage Cassandra : CQL généré, cohérence, TTL, lectures (session factice)."""
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from cassandra import ConsistencyLevel

from mobility.storage import cassandra as cass
from mobility.storage.cassandra import CassandraStore
from tests.conftest import FakeSession, FleetRow, HistoryRow
from tests.factories import SNAPSHOT_TS


def test_keyspace_cql_uses_network_topology_with_rf():
    cql = cass.keyspace_cql("mobility", "datacenter1", 3)
    assert "NetworkTopologyStrategy" in cql
    assert "'datacenter1': 3" in cql
    assert cql.startswith("CREATE KEYSPACE IF NOT EXISTS mobility")


@pytest.mark.parametrize(("keyspace", "dc", "rf"), [("bad-name", "dc1", 3), ("ks", "dc'1", 3), ("ks", "dc1", 0)])
def test_keyspace_cql_rejects_invalid_input(keyspace, dc, rf):
    with pytest.raises(ValueError):
        cass.keyspace_cql(keyspace, dc, rf)


def test_tables_have_partition_and_clustering_keys():
    vehicle_table, fleet_table = cass.table_cql("mobility")
    assert "PRIMARY KEY ((bike_id), snapshot_ts)" in vehicle_table
    assert "PRIMARY KEY ((day), snapshot_ts)" in fleet_table
    assert "CLUSTERING ORDER BY (snapshot_ts DESC)" in vehicle_table


def test_ensure_schema_executes_keyspace_then_tables(fake_session):
    CassandraStore(fake_session, "mobility").ensure_schema("datacenter1", 3)
    executed = [stmt for stmt, _ in fake_session.executed]
    assert executed[0].startswith("CREATE KEYSPACE")
    assert len(executed) == 3


def test_write_vehicle_snapshots_uses_ttl_and_write_consistency(monkeypatch, fake_session):
    captured = {}

    def fake_concurrent(session, stmt, params, concurrency, raise_on_first_error):
        captured.update(stmt=stmt, params=params, concurrency=concurrency)
        return [SimpleNamespace(success=True, result_or_exc=None) for _ in params]

    monkeypatch.setattr("cassandra.concurrent.execute_concurrent_with_args", fake_concurrent)
    store = CassandraStore(fake_session, "mobility", write_consistency="QUORUM", ttl_seconds=3600)
    rows = [{"bike_id": "b1", "snapshot_ts": SNAPSHOT_TS, "battery_pct": 50.0},
            {"bike_id": "b2", "snapshot_ts": SNAPSHOT_TS}]

    assert store.write_vehicle_snapshots(rows) == 2
    assert "USING TTL 3600" in captured["stmt"].cql
    assert captured["stmt"].consistency_level == ConsistencyLevel.QUORUM
    assert captured["params"][0][0] == "b1"
    assert len(captured["params"][0]) == len(cass.VEHICLE_HISTORY_COLUMNS)
    # La requête préparée est réutilisée d'un snapshot à l'autre.
    store.write_vehicle_snapshots(rows)
    assert len(fake_session.prepared) == 1


def test_write_vehicle_snapshots_reports_failures(monkeypatch, fake_session):
    monkeypatch.setattr(
        "cassandra.concurrent.execute_concurrent_with_args",
        lambda *a, **k: [SimpleNamespace(success=False, result_or_exc="Unavailable: 2 required, 1 alive")],
    )
    with pytest.raises(RuntimeError, match="1 écritures Cassandra en échec"):
        CassandraStore(fake_session, "mobility").write_vehicle_snapshots([{"bike_id": "b1"}])


def test_write_vehicle_snapshots_empty(fake_session):
    assert CassandraStore(fake_session, "mobility").write_vehicle_snapshots([]) == 0


def test_write_fleet_snapshot_partitions_by_utc_day(fake_session):
    store = CassandraStore(fake_session, "mobility")
    store.write_fleet_snapshot(SNAPSHOT_TS, {"total_vehicles": 10, "critical_vehicles": 2},
                               {"temperature_c": 5.5})
    stmt, params = fake_session.executed[-1]
    assert "fleet_snapshots_by_day" in stmt.cql
    values = dict(zip(cass.FLEET_COLUMNS, params))
    assert values["day"] == date(2026, 12, 4)
    assert values["total_vehicles"] == 10
    assert values["temperature_c"] == 5.5


def test_unknown_consistency_level(fake_session):
    store = CassandraStore(fake_session, "mobility", read_consistency="SOMETIMES")
    with pytest.raises(ValueError, match="SOMETIMES"):
        store.vehicle_history("b1")


def test_vehicle_history_returns_utc_rows():
    naive = datetime(2026, 12, 4, 9, 0)
    session = FakeSession(rows=[HistoryRow("b1", naive, 42.0, 30.0, 48.85, 2.35, "available", "ok")])
    store = CassandraStore(session, "mobility", read_consistency="ONE")
    history = store.vehicle_history("b1", limit=10)
    assert history[0]["snapshot_ts"] == naive.replace(tzinfo=timezone.utc)
    assert session.executed[-1][1] == ("b1", 10)
    assert session.prepared[0].consistency_level == ConsistencyLevel.ONE


def test_fleet_history_reads_each_day_partition():
    start = datetime(2026, 12, 2, 22, tzinfo=timezone.utc)
    end = datetime(2026, 12, 4, 1, tzinfo=timezone.utc)
    session = FakeSession(rows=[FleetRow(date(2026, 12, 3), datetime(2026, 12, 3, 8), 100, 90, 5, 50.0)])
    history = CassandraStore(session, "mobility").fleet_history(start, end)
    queried_days = [params[0] for _, params in session.executed]
    assert queried_days == [date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4)]
    assert len(history) == 3


def test_node_status_and_close():
    hosts = [SimpleNamespace(address="10.0.0.1", datacenter="datacenter1", rack="rack1", is_up=True),
             SimpleNamespace(address="10.0.0.2", datacenter="datacenter1", rack="rack1", is_up=False)]
    shutdown = []
    cluster = SimpleNamespace(metadata=SimpleNamespace(all_hosts=lambda: hosts),
                              shutdown=lambda: shutdown.append(True))
    store = CassandraStore(FakeSession(), "mobility", cluster=cluster)
    assert [n["is_up"] for n in store.node_status()] == [True, False]
    store.close()
    assert shutdown == [True]
    assert CassandraStore(FakeSession(), "mobility").node_status() == []
