"""Stockage Cassandra : historique des snapshots de chaque véhicule.

Modèle orienté requête (voir database/cassandra/schema.cql et docs/cassandra.md) :

``vehicle_snapshots_by_vehicle``
    PRIMARY KEY ((bike_id), snapshot_ts) — clustering DESC.
    Requête servie : « historique d'un véhicule, du plus récent au plus ancien »
    (fiche de détail du dashboard). Une partition = un véhicule : la taille reste
    bornée grâce au TTL (7 jours par défaut, ~2 000 lignes par partition à 5 min).

``fleet_snapshots_by_day``
    PRIMARY KEY ((day), snapshot_ts) — clustering DESC.
    Agrégats de flotte par snapshot, partitionnés par jour (UTC) pour borner la
    taille des partitions et lire une période jour par jour.

Le keyspace est créé avec ``NetworkTopologyStrategy`` et un facteur de
réplication configurable (3 sur le cluster Kubernetes, 1 en développement local).
"""
from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,47}$")

VEHICLE_HISTORY_COLUMNS = (
    "bike_id", "snapshot_ts", "vehicle_type_id", "lat", "lon", "battery_pct",
    "range_km", "status", "battery_level", "is_disabled", "is_reserved", "last_reported",
)
FLEET_COLUMNS = (
    "day", "snapshot_ts", "total_vehicles", "available_vehicles", "disabled_vehicles",
    "reserved_vehicles", "critical_vehicles", "avg_battery_pct", "avg_range_km", "temperature_c",
)


def _identifier(name: str, kind: str) -> str:
    """Valide un nom de keyspace/datacenter (interpolé dans le CQL, donc contrôlé)."""
    if not _IDENTIFIER.match(name):
        raise ValueError(f"Nom de {kind} Cassandra invalide : {name!r}")
    return name


def keyspace_cql(keyspace: str, datacenter: str, replication_factor: int) -> str:
    if replication_factor < 1:
        raise ValueError("Le facteur de réplication doit être >= 1.")
    return (
        f"CREATE KEYSPACE IF NOT EXISTS {_identifier(keyspace, 'keyspace')} WITH replication = "
        f"{{'class': 'NetworkTopologyStrategy', '{_identifier(datacenter, 'datacenter')}': {replication_factor}}}"
    )


def table_cql(keyspace: str) -> list[str]:
    ks = _identifier(keyspace, "keyspace")
    return [
        f"""CREATE TABLE IF NOT EXISTS {ks}.vehicle_snapshots_by_vehicle (
            bike_id text,
            snapshot_ts timestamp,
            vehicle_type_id text,
            lat double,
            lon double,
            battery_pct double,
            range_km double,
            status text,
            battery_level text,
            is_disabled boolean,
            is_reserved boolean,
            last_reported timestamp,
            PRIMARY KEY ((bike_id), snapshot_ts)
        ) WITH CLUSTERING ORDER BY (snapshot_ts DESC)""",
        f"""CREATE TABLE IF NOT EXISTS {ks}.fleet_snapshots_by_day (
            day date,
            snapshot_ts timestamp,
            total_vehicles int,
            available_vehicles int,
            disabled_vehicles int,
            reserved_vehicles int,
            critical_vehicles int,
            avg_battery_pct double,
            avg_range_km double,
            temperature_c double,
            PRIMARY KEY ((day), snapshot_ts)
        ) WITH CLUSTERING ORDER BY (snapshot_ts DESC)""",
    ]


def _utc(value: Any) -> Any:
    """Le driver renvoie des datetimes naïfs en UTC : on rend le fuseau explicite."""
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class CassandraStore:
    """Écrit et lit l'historique. La session est injectée (facilite les tests)."""

    def __init__(self, session: Any, keyspace: str, *, write_consistency: str = "LOCAL_QUORUM",
                 read_consistency: str = "LOCAL_ONE", ttl_seconds: int = 7 * 24 * 3600,
                 cluster: Any = None) -> None:
        self.session = session
        self.keyspace = _identifier(keyspace, "keyspace")
        self.write_consistency = write_consistency
        self.read_consistency = read_consistency
        self.ttl_seconds = int(ttl_seconds)
        self.cluster = cluster
        self._prepared: dict[str, Any] = {}

    # ------------------------------------------------------------- connexion
    @classmethod
    def connect(cls, settings: Any) -> CassandraStore:  # pragma: no cover - nécessite un cluster réel
        """Ouvre une session sur le cluster (politique de routage locale au datacenter)."""
        from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile
        from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy

        profile = ExecutionProfile(
            load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc=settings.cassandra_datacenter)),
            request_timeout=30,
        )
        cluster = Cluster(
            contact_points=list(settings.cassandra_hosts),
            port=settings.cassandra_port,
            execution_profiles={EXEC_PROFILE_DEFAULT: profile},
            connect_timeout=15,
        )
        session = cluster.connect()
        return cls(
            session,
            settings.cassandra_keyspace,
            write_consistency=settings.cassandra_write_consistency,
            read_consistency=settings.cassandra_read_consistency,
            ttl_seconds=settings.cassandra_snapshot_ttl_seconds,
            cluster=cluster,
        )

    def close(self) -> None:
        if self.cluster is not None:
            self.cluster.shutdown()

    # ---------------------------------------------------------------- schéma
    def ensure_schema(self, datacenter: str, replication_factor: int) -> None:
        self.session.execute(keyspace_cql(self.keyspace, datacenter, replication_factor))
        for statement in table_cql(self.keyspace):
            self.session.execute(statement)

    # ----------------------------------------------------------- utilitaires
    @staticmethod
    def _consistency(name: str) -> int:
        from cassandra import ConsistencyLevel

        try:
            return getattr(ConsistencyLevel, name)
        except AttributeError as exc:
            raise ValueError(f"Niveau de cohérence inconnu : {name}") from exc

    def _statement(self, key: str, cql: str, consistency: str) -> Any:
        if key not in self._prepared:
            prepared = self.session.prepare(cql)
            prepared.consistency_level = self._consistency(consistency)
            self._prepared[key] = prepared
        return self._prepared[key]

    # --------------------------------------------------------------- écriture
    def write_vehicle_snapshots(self, rows: Sequence[Mapping[str, Any]], concurrency: int = 64) -> int:
        """Insère une ligne par véhicule pour le snapshot courant (avec TTL)."""
        from cassandra.concurrent import execute_concurrent_with_args

        if not rows:
            return 0
        columns = ", ".join(VEHICLE_HISTORY_COLUMNS)
        markers = ", ".join("?" for _ in VEHICLE_HISTORY_COLUMNS)
        stmt = self._statement(
            "insert_vehicle",
            f"INSERT INTO {self.keyspace}.vehicle_snapshots_by_vehicle ({columns}) "
            f"VALUES ({markers}) USING TTL {self.ttl_seconds}",
            self.write_consistency,
        )
        params = [tuple(row.get(c) for c in VEHICLE_HISTORY_COLUMNS) for row in rows]
        results = execute_concurrent_with_args(self.session, stmt, params, concurrency=concurrency,
                                               raise_on_first_error=False)
        failures = [r for r in results if not r.success]
        if failures:
            raise RuntimeError(f"{len(failures)} écritures Cassandra en échec (ex. : {failures[0].result_or_exc})")
        return len(params)

    def write_fleet_snapshot(self, snapshot_ts: datetime, kpis: Mapping[str, Any],
                             weather: Mapping[str, Any] | None) -> None:
        stmt = self._statement(
            "insert_fleet",
            f"INSERT INTO {self.keyspace}.fleet_snapshots_by_day ({', '.join(FLEET_COLUMNS)}) "
            f"VALUES ({', '.join('?' for _ in FLEET_COLUMNS)}) USING TTL {self.ttl_seconds}",
            self.write_consistency,
        )
        values = {**kpis, "day": snapshot_ts.astimezone(timezone.utc).date(), "snapshot_ts": snapshot_ts,
                  "temperature_c": weather.get("temperature_c") if weather else None}
        self.session.execute(stmt, tuple(values.get(c) for c in FLEET_COLUMNS))

    # ---------------------------------------------------------------- lecture
    def vehicle_history(self, bike_id: str, limit: int = 288) -> list[dict[str, Any]]:
        stmt = self._statement(
            "select_vehicle",
            f"SELECT * FROM {self.keyspace}.vehicle_snapshots_by_vehicle WHERE bike_id = ? LIMIT ?",
            self.read_consistency,
        )
        rows = self.session.execute(stmt, (bike_id, int(limit)))
        return [{k: _utc(v) for k, v in row._asdict().items()} for row in rows]

    def fleet_history(self, start: datetime, end: datetime, limit_per_day: int = 500) -> list[dict[str, Any]]:
        """Agrégats de flotte entre deux dates, lus partition (jour) par partition."""
        stmt = self._statement(
            "select_fleet",
            f"SELECT * FROM {self.keyspace}.fleet_snapshots_by_day "
            f"WHERE day = ? AND snapshot_ts >= ? AND snapshot_ts <= ? LIMIT ?",
            self.read_consistency,
        )
        result: list[dict[str, Any]] = []
        for day in _days_between(start, end):
            rows = self.session.execute(stmt, (day, start, end, int(limit_per_day)))
            result.extend({k: _utc(v) for k, v in row._asdict().items()} for row in rows)
        return sorted(result, key=lambda r: r["snapshot_ts"])

    def node_status(self) -> list[dict[str, Any]]:
        """État des nœuds vus par le driver (exposé en métrique Prometheus)."""
        if self.cluster is None or self.cluster.metadata is None:
            return []
        return [
            {"address": str(host.address), "datacenter": host.datacenter, "rack": host.rack,
             "is_up": bool(host.is_up)}
            for host in self.cluster.metadata.all_hosts()
        ]


def _days_between(start: datetime, end: datetime) -> Iterable[date]:
    current = start.astimezone(timezone.utc).date()
    last = end.astimezone(timezone.utc).date()
    while current <= last:
        yield current
        current += timedelta(days=1)
