"""Stockage PostgreSQL (SQLAlchemy Core).

Le schéma est déclaré ici et créé au démarrage (``create_schema``) : il est aussi
exporté en SQL dans database/postgres/schema.sql pour la documentation.
Les requêtes restent portables (PostgreSQL en production, SQLite en mémoire
dans les tests) ; seul l'« upsert » dépend du dialecte.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Engine,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    func,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.dialects import postgresql, sqlite

metadata = MetaData()

vehicle_types = Table(
    "vehicle_types",
    metadata,
    Column("vehicle_type_id", String(64), primary_key=True),
    Column("form_factor", String(32)),
    Column("propulsion_type", String(32)),
    Column("max_range_km", Float),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

vehicles_current = Table(
    "vehicles_current",
    metadata,
    Column("bike_id", String(64), primary_key=True),
    Column("vehicle_type_id", String(64), nullable=False, index=True),
    Column("lat", Float, nullable=False),
    Column("lon", Float, nullable=False),
    Column("battery_pct", Float, index=True),
    Column("range_km", Float),
    Column("is_disabled", Boolean, nullable=False),
    Column("is_reserved", Boolean, nullable=False),
    Column("is_available", Boolean, nullable=False, index=True),
    Column("status", String(16), nullable=False),
    Column("battery_level", String(16), nullable=False, index=True),
    Column("last_reported", DateTime(timezone=True)),
    Column("snapshot_ts", DateTime(timezone=True), nullable=False),
)

fleet_snapshots = Table(
    "fleet_snapshots",
    metadata,
    Column("snapshot_ts", DateTime(timezone=True), primary_key=True),
    Column("total_vehicles", Integer, nullable=False),
    Column("available_vehicles", Integer, nullable=False),
    Column("disabled_vehicles", Integer, nullable=False),
    Column("reserved_vehicles", Integer, nullable=False),
    Column("critical_vehicles", Integer, nullable=False),
    Column("low_battery_vehicles", Integer, nullable=False),
    Column("ok_battery_vehicles", Integer, nullable=False),
    Column("unknown_battery_vehicles", Integer, nullable=False),
    Column("avg_battery_pct", Float),
    Column("avg_range_km", Float),
    Column("availability_rate_pct", Float),
    Column("temperature_c", Float),
    Column("humidity_pct", Float),
    Column("precipitation_mm", Float),
    Column("wind_speed_kmh", Float),
)

weather_observations = Table(
    "weather_observations",
    metadata,
    Column("observed_at", DateTime(timezone=True), primary_key=True),
    Column("temperature_c", Float),
    Column("humidity_pct", Float),
    Column("precipitation_mm", Float),
    Column("wind_speed_kmh", Float),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
)

ingestion_runs = Table(
    "ingestion_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("status", String(16), nullable=False),  # running | success | partial | failed
    Column("snapshot_ts", DateTime(timezone=True)),
    Column("feed_last_updated", DateTime(timezone=True)),
    Column("vehicles_received", Integer),
    Column("vehicles_loaded", Integer),
    Column("rejected_missing_id", Integer),
    Column("rejected_duplicates", Integer),
    Column("rejected_coordinates", Integer),
    Column("invalid_battery", Integer),
    Column("invalid_range", Integer),
    Column("cassandra_rows", Integer),
    Column("duration_seconds", Float),
    Column("error_message", Text),
)

TABLES = {t.name: t for t in metadata.sorted_tables}


@dataclass(frozen=True)
class VehicleFilters:
    """Filtres du dashboard, appliqués en SQL sur ``vehicles_current``."""

    min_battery: float | None = None
    max_battery: float | None = None
    min_range_km: float | None = None
    max_range_km: float | None = None
    available: bool | None = None
    vehicle_types: tuple[str, ...] = ()
    battery_levels: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()


def _as_utc(value: datetime | None) -> datetime | None:
    """SQLite renvoie des dates naïves : on les remet en UTC pour l'API."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _row_to_dict(row: Any) -> dict[str, Any]:
    data = dict(row._mapping)
    return {k: _as_utc(v) if isinstance(v, datetime) else v for k, v in data.items()}


class PostgresRepository:
    """Lecture/écriture des données relationnelles."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @classmethod
    def from_url(cls, url: str, **engine_kwargs: Any) -> PostgresRepository:
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        kwargs.update(engine_kwargs)
        return cls(create_engine(url, **kwargs))

    # ------------------------------------------------------------------ schéma
    def create_schema(self) -> None:
        """Crée les tables absentes (idempotent)."""
        metadata.create_all(self.engine)

    def ping(self) -> bool:
        """Vrai si la base répond (utilisé par le health check)."""
        with self.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True

    # --------------------------------------------------------------- écriture
    def _upsert(self, conn: Any, table: Table, rows: Sequence[Mapping[str, Any]], keys: list[str]) -> None:
        if not rows:
            return
        dialect_insert = postgresql.insert if conn.dialect.name == "postgresql" else sqlite.insert
        stmt = dialect_insert(table).values(list(rows))
        updates = {c.name: stmt.excluded[c.name] for c in table.columns if c.name not in keys}
        conn.execute(stmt.on_conflict_do_update(index_elements=keys, set_=updates))

    def upsert_vehicle_types(self, rows: Iterable[Mapping[str, Any]], updated_at: datetime) -> None:
        payload = [{**row, "updated_at": updated_at} for row in rows]
        with self.engine.begin() as conn:
            self._upsert(conn, vehicle_types, payload, ["vehicle_type_id"])

    def replace_current_vehicles(self, rows: Sequence[Mapping[str, Any]]) -> int:
        """Remplace l'état courant par le dernier snapshot, en une transaction.

        Un véhicule absent du flux (loué, retiré) disparaît de l'état courant ;
        son historique reste dans Cassandra.
        """
        columns = [c.name for c in vehicles_current.columns]
        payload = [{c: row.get(c) for c in columns} for row in rows]
        with self.engine.begin() as conn:
            conn.execute(delete(vehicles_current))
            if payload:
                conn.execute(insert(vehicles_current), payload)
        return len(payload)

    def insert_fleet_snapshot(self, snapshot_ts: datetime, kpis: Mapping[str, Any],
                              weather: Mapping[str, Any] | None) -> None:
        columns = {c.name for c in fleet_snapshots.columns}
        row = {k: v for k, v in kpis.items() if k in columns}
        row["snapshot_ts"] = snapshot_ts
        for key in ("temperature_c", "humidity_pct", "precipitation_mm", "wind_speed_kmh"):
            row[key] = weather.get(key) if weather else None
        with self.engine.begin() as conn:
            self._upsert(conn, fleet_snapshots, [row], ["snapshot_ts"])

    def upsert_weather(self, observation: Mapping[str, Any], fetched_at: datetime) -> None:
        with self.engine.begin() as conn:
            self._upsert(conn, weather_observations, [{**observation, "fetched_at": fetched_at}], ["observed_at"])

    def start_run(self, started_at: datetime) -> int:
        with self.engine.begin() as conn:
            result = conn.execute(insert(ingestion_runs).values(started_at=started_at, status="running"))
            return int(result.inserted_primary_key[0])

    def finish_run(self, run_id: int, **fields: Any) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(ingestion_runs).where(ingestion_runs.c.id == run_id).values(**fields))

    # ---------------------------------------------------------------- lecture
    def list_vehicles(self, filters: VehicleFilters | None = None, limit: int | None = None,
                      offset: int = 0) -> list[dict[str, Any]]:
        stmt = self._filtered(select(vehicles_current), filters).order_by(vehicles_current.c.bike_id)
        if limit is not None:
            stmt = stmt.limit(limit).offset(offset)
        with self.engine.connect() as conn:
            return [_row_to_dict(r) for r in conn.execute(stmt)]

    def count_vehicles(self, filters: VehicleFilters | None = None) -> int:
        stmt = self._filtered(select(func.count()).select_from(vehicles_current), filters)
        with self.engine.connect() as conn:
            return int(conn.execute(stmt).scalar_one())

    @staticmethod
    def _filtered(stmt: Any, filters: VehicleFilters | None) -> Any:
        if filters is None:
            return stmt
        c = vehicles_current.c
        if filters.min_battery is not None:
            stmt = stmt.where(c.battery_pct >= filters.min_battery)
        if filters.max_battery is not None:
            stmt = stmt.where(c.battery_pct <= filters.max_battery)
        if filters.min_range_km is not None:
            stmt = stmt.where(c.range_km >= filters.min_range_km)
        if filters.max_range_km is not None:
            stmt = stmt.where(c.range_km <= filters.max_range_km)
        if filters.available is not None:
            stmt = stmt.where(c.is_available.is_(filters.available))
        if filters.vehicle_types:
            stmt = stmt.where(c.vehicle_type_id.in_(filters.vehicle_types))
        if filters.battery_levels:
            stmt = stmt.where(c.battery_level.in_(filters.battery_levels))
        if filters.statuses:
            stmt = stmt.where(c.status.in_(filters.statuses))
        return stmt

    def get_vehicle(self, bike_id: str) -> dict[str, Any] | None:
        stmt = select(vehicles_current).where(vehicles_current.c.bike_id == bike_id)
        with self.engine.connect() as conn:
            row = conn.execute(stmt).first()
        return _row_to_dict(row) if row else None

    def list_vehicle_types(self) -> list[dict[str, Any]]:
        stmt = select(vehicle_types).order_by(vehicle_types.c.vehicle_type_id)
        with self.engine.connect() as conn:
            return [_row_to_dict(r) for r in conn.execute(stmt)]

    def fleet_history(self, start: datetime | None = None, end: datetime | None = None,
                      limit: int = 2000) -> list[dict[str, Any]]:
        """Agrégats par snapshot, du plus ancien au plus récent (courbes d'évolution)."""
        c = fleet_snapshots.c
        stmt = select(fleet_snapshots)
        if start is not None:
            stmt = stmt.where(c.snapshot_ts >= start)
        if end is not None:
            stmt = stmt.where(c.snapshot_ts <= end)
        # On prend les `limit` plus récents puis on remet dans l'ordre chronologique.
        stmt = stmt.order_by(c.snapshot_ts.desc()).limit(limit)
        with self.engine.connect() as conn:
            rows = [_row_to_dict(r) for r in conn.execute(stmt)]
        return list(reversed(rows))

    def latest_weather(self) -> dict[str, Any] | None:
        stmt = select(weather_observations).order_by(weather_observations.c.observed_at.desc()).limit(1)
        with self.engine.connect() as conn:
            row = conn.execute(stmt).first()
        return _row_to_dict(row) if row else None

    def latest_run(self, successful_only: bool = False) -> dict[str, Any] | None:
        stmt = select(ingestion_runs)
        if successful_only:
            stmt = stmt.where(ingestion_runs.c.status.in_(("success", "partial")))
        stmt = stmt.order_by(ingestion_runs.c.id.desc()).limit(1)
        with self.engine.connect() as conn:
            row = conn.execute(stmt).first()
        return _row_to_dict(row) if row else None

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        stmt = select(ingestion_runs).order_by(ingestion_runs.c.id.desc()).limit(limit)
        with self.engine.connect() as conn:
            return [_row_to_dict(r) for r in conn.execute(stmt)]
