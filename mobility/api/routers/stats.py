"""Indicateurs et répartitions, recalculés selon les filtres du dashboard."""
from __future__ import annotations

from fastapi import APIRouter

from mobility.api.dependencies import Filters, Repository
from mobility.api.openapi import DATABASE_ERRORS, VALIDATION_ERRORS
from mobility.api.schemas import BatteryDistribution, FleetKpis, RangeDistribution, StatusCount
from mobility.domain import kpis

router = APIRouter(prefix="/api", tags=["stats"], responses={**VALIDATION_ERRORS, **DATABASE_ERRORS})


@router.get("/kpis", response_model=FleetKpis, summary="Indicateurs clés de la flotte")
def fleet_kpis(repository: Repository, filters: Filters) -> FleetKpis:
    """Total, disponibles, batterie moyenne, critiques (< 20 %), désactivés, réservés, autonomie moyenne."""
    result = kpis.compute_fleet_kpis(repository.list_vehicles(filters))
    last_run = repository.latest_run(successful_only=True)
    return FleetKpis(**result, last_ingestion_at=last_run.get("snapshot_ts") if last_run else None)


@router.get("/stats/battery", response_model=BatteryDistribution, summary="Répartition des niveaux de batterie")
def battery_stats(repository: Repository, filters: Filters) -> BatteryDistribution:
    """Histogramme par tranche de 10 % et comptage par niveau (critique / faible / correct / inconnu)."""
    return BatteryDistribution(**kpis.battery_distribution(repository.list_vehicles(filters)))


@router.get("/stats/range", response_model=RangeDistribution, summary="Distribution des autonomies")
def range_stats(repository: Repository, filters: Filters) -> RangeDistribution:
    """Nombre de véhicules par tranche de 10 km d'autonomie (la dernière tranche inclut 100 km et plus)."""
    return RangeDistribution(**kpis.range_distribution(repository.list_vehicles(filters)))


@router.get("/stats/status", response_model=list[StatusCount], summary="Répartition des statuts")
def status_stats(repository: Repository, filters: Filters) -> list[StatusCount]:
    """Répartition disponible / réservé / désactivé (la désactivation prime sur la réservation)."""
    return [StatusCount(**item) for item in kpis.status_distribution(repository.list_vehicles(filters))]
