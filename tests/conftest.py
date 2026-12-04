"""Fixtures partagées.

Les tests n'appellent jamais les API externes ni de vraies bases :
- PostgreSQL est remplacé par SQLite en mémoire (mêmes requêtes SQLAlchemy) ;
- Cassandra par une fausse session qui enregistre les requêtes ;
- Dott et Open-Meteo par des réponses contrôlées (fixtures).
"""
from __future__ import annotations

from collections import namedtuple
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from mobility.config import Settings
from mobility.storage.postgres import PostgresRepository
from tests.factories import make_raw_vehicle


@pytest.fixture
def raw_vehicles() -> list[dict[str, Any]]:
    """Jeu de test couvrant chaque niveau de batterie et chaque statut."""
    return [
        make_raw_vehicle("crit-1", current_fuel_percent=0.10, current_range_meters=5000),
        make_raw_vehicle("crit-2", current_fuel_percent=0.19, current_range_meters=9000, is_reserved=True),
        make_raw_vehicle("low-1", current_fuel_percent=0.20, current_range_meters=15000),
        make_raw_vehicle("low-2", current_fuel_percent=0.39, current_range_meters=25000, is_disabled=True),
        make_raw_vehicle("ok-1", current_fuel_percent=0.40, current_range_meters=40000),
        make_raw_vehicle("ok-2", current_fuel_percent=1.0, current_range_meters=100000,
                         vehicle_type_id="dott_scooter"),
    ]


@pytest.fixture
def sqlite_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    yield engine
    engine.dispose()


@pytest.fixture
def repository(sqlite_engine) -> PostgresRepository:
    repo = PostgresRepository(sqlite_engine)
    repo.create_schema()
    return repo


@pytest.fixture
def settings() -> Settings:
    return Settings(cassandra_enabled=False, database_url_override="sqlite://")


# ----------------------------------------------------------------- Cassandra
class FakePrepared:
    def __init__(self, cql: str) -> None:
        self.cql = cql
        self.consistency_level = None


class FakeSession:
    """Session Cassandra factice : enregistre les requêtes, renvoie des lignes programmées."""

    def __init__(self, rows: list[Any] | None = None) -> None:
        self.executed: list[tuple[Any, Any]] = []
        self.prepared: list[FakePrepared] = []
        self.rows = rows or []

    def prepare(self, cql: str) -> FakePrepared:
        stmt = FakePrepared(cql)
        self.prepared.append(stmt)
        return stmt

    def execute(self, stmt: Any, params: Any = None) -> list[Any]:
        self.executed.append((stmt, params))
        return list(self.rows)


HistoryRow = namedtuple("HistoryRow", ["bike_id", "snapshot_ts", "battery_pct", "range_km", "lat", "lon",
                                       "status", "battery_level"])
FleetRow = namedtuple("FleetRow", ["day", "snapshot_ts", "total_vehicles", "available_vehicles",
                                   "critical_vehicles", "avg_battery_pct"])


@pytest.fixture
def fake_session() -> FakeSession:
    return FakeSession()
