"""Véhicules : liste filtrée (carte, tableau) et fiche de détail."""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from mobility.api.dependencies import Cassandra, Filters, Repository
from mobility.api.openapi import DATABASE_ERRORS, NOT_FOUND, VALIDATION_ERRORS
from mobility.api.schemas import VehicleDetail, VehicleHistoryPoint, VehicleList
from mobility.domain.rules import CRITICAL_BATTERY_THRESHOLD
from mobility.storage.postgres import VehicleFilters

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/vehicles", tags=["vehicles"], responses={**VALIDATION_ERRORS, **DATABASE_ERRORS})

MAX_LIMIT = 10_000


@router.get("", response_model=VehicleList, summary="Liste filtrée des véhicules (état courant)")
def list_vehicles(
    repository: Repository,
    filters: Filters,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT, description="Taille de page")] = 1000,
    offset: Annotated[int, Query(ge=0, description="Décalage de pagination")] = 0,
) -> VehicleList:
    """Véhicules du dernier snapshot. Tous les filtres sont combinés (ET logique)."""
    items = repository.list_vehicles(filters, limit=limit, offset=offset)
    return VehicleList(total=repository.count_vehicles(filters), limit=limit, offset=offset, items=items)


@router.get("/critical", response_model=VehicleList,
            summary="Cas d'usage : véhicules dont la batterie est inférieure à 20 %")
def critical_vehicles(
    repository: Repository,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = MAX_LIMIT,
) -> VehicleList:
    """Raccourci pour l'équipe terrain : équivalent de ``/api/vehicles?battery_level=critical``."""
    filters = VehicleFilters(battery_levels=("critical",))
    items = repository.list_vehicles(filters, limit=limit)
    # Tri par charge croissante : les plus urgents d'abord.
    items.sort(key=lambda v: v["battery_pct"] if v["battery_pct"] is not None else CRITICAL_BATTERY_THRESHOLD)
    return VehicleList(total=repository.count_vehicles(filters), limit=limit, offset=0, items=items)


@router.get("/{bike_id}", response_model=VehicleDetail, summary="Fiche de détail d'un véhicule",
            responses=NOT_FOUND)
def vehicle_detail(
    bike_id: str,
    repository: Repository,
    cassandra: Cassandra,
    history_limit: Annotated[int, Query(ge=0, le=2000, description="Nb de snapshots d'historique")] = 48,
) -> VehicleDetail:
    """État courant (PostgreSQL) + derniers snapshots du véhicule (Cassandra)."""
    vehicle = repository.get_vehicle(bike_id)
    if vehicle is None:
        raise HTTPException(status_code=404, detail=f"Véhicule {bike_id} introuvable dans le dernier snapshot.")

    history: list[VehicleHistoryPoint] = []
    history_available = False
    if cassandra is not None and history_limit > 0:
        try:
            history = [VehicleHistoryPoint(**row) for row in cassandra.vehicle_history(bike_id, history_limit)]
            history_available = True
        except Exception as exc:  # noqa: BLE001 - l'historique est un complément, pas un prérequis
            logger.warning("Historique Cassandra indisponible pour %s : %s", bike_id, exc)
    return VehicleDetail(**vehicle, history=history, history_available=history_available)
