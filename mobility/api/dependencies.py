"""Dépendances FastAPI : accès aux stockages et lecture des filtres communs."""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query, Request

from mobility.storage.cassandra import CassandraStore
from mobility.storage.postgres import PostgresRepository, VehicleFilters

logger = logging.getLogger(__name__)


class CassandraProvider:
    """Connexion Cassandra paresseuse et tolérante aux pannes.

    L'API doit rester disponible si Cassandra ne l'est pas (seul l'historique
    détaillé est alors indisponible). La reconnexion est retentée au plus une
    fois toutes les ``retry_seconds`` pour ne pas ralentir chaque requête.
    """

    def __init__(self, connect: Callable[[], CassandraStore] | None, retry_seconds: float = 30.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._connect = connect
        self._retry_seconds = retry_seconds
        self._clock = clock
        self._store: CassandraStore | None = None
        self._last_attempt: float | None = None
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self._connect is not None

    def get(self) -> CassandraStore | None:
        if self._connect is None or self._store is not None:
            return self._store
        with self._lock:
            now = self._clock()
            if self._store is None and (self._last_attempt is None or now - self._last_attempt >= self._retry_seconds):
                self._last_attempt = now
                try:
                    self._store = self._connect()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Cassandra injoignable : %s", exc)
        return self._store

    def close(self) -> None:
        if self._store is not None:
            self._store.close()
            self._store = None


def get_repository(request: Request) -> PostgresRepository:
    return request.app.state.repository


def get_cassandra(request: Request) -> CassandraStore | None:
    return request.app.state.cassandra.get()


Repository = Annotated[PostgresRepository, Depends(get_repository)]
Cassandra = Annotated[Any, Depends(get_cassandra)]

LEVELS = {"critical", "low", "ok", "unknown"}
STATUSES = {"available", "reserved", "disabled"}


def _check_choices(values: list[str] | None, allowed: set[str], name: str) -> tuple[str, ...]:
    if not values:
        return ()
    invalid = sorted(set(values) - allowed)
    if invalid:
        raise HTTPException(status_code=422,
                            detail=f"Valeur(s) invalide(s) pour {name} : {', '.join(invalid)}. "
                                   f"Valeurs acceptées : {', '.join(sorted(allowed))}.")
    return tuple(values)


def vehicle_filters(
    min_battery: Annotated[float | None, Query(ge=0, le=100, description="Batterie minimale (%)")] = None,
    max_battery: Annotated[float | None, Query(ge=0, le=100, description="Batterie maximale (%)")] = None,
    min_range_km: Annotated[float | None, Query(ge=0, description="Autonomie minimale (km)")] = None,
    max_range_km: Annotated[float | None, Query(ge=0, description="Autonomie maximale (km)")] = None,
    available: Annotated[bool | None, Query(description="true = disponibles uniquement")] = None,
    vehicle_type: Annotated[list[str] | None, Query(description="Type(s) de véhicule")] = None,
    battery_level: Annotated[list[str] | None, Query(description="critical | low | ok | unknown")] = None,
    status: Annotated[list[str] | None, Query(description="available | reserved | disabled")] = None,
) -> VehicleFilters:
    """Filtres communs à /api/vehicles, /api/kpis et /api/stats/*."""
    if min_battery is not None and max_battery is not None and min_battery > max_battery:
        raise HTTPException(status_code=422, detail="min_battery doit être inférieur ou égal à max_battery.")
    if min_range_km is not None and max_range_km is not None and min_range_km > max_range_km:
        raise HTTPException(status_code=422, detail="min_range_km doit être inférieur ou égal à max_range_km.")
    return VehicleFilters(
        min_battery=min_battery,
        max_battery=max_battery,
        min_range_km=min_range_km,
        max_range_km=max_range_km,
        available=available,
        vehicle_types=tuple(vehicle_type or ()),
        battery_levels=_check_choices(battery_level, LEVELS, "battery_level"),
        statuses=_check_choices(status, STATUSES, "status"),
    )


Filters = Annotated[VehicleFilters, Depends(vehicle_filters)]
