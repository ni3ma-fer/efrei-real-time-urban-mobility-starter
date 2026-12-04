"""Référentiels et métadonnées : types de véhicules, météo, journal des ingestions."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from mobility.api.dependencies import Repository
from mobility.api.openapi import DATABASE_ERRORS, NOT_FOUND
from mobility.api.schemas import IngestionRun, VehicleType, Weather

router = APIRouter(prefix="/api", tags=["reference"], responses=DATABASE_ERRORS)


@router.get("/vehicle-types", response_model=list[VehicleType], summary="Types de véhicules (filtre)")
def vehicle_types(repository: Repository) -> list[VehicleType]:
    """Types publiés par le flux GBFS ``vehicle_types`` ; alimente le filtre « type de véhicule »."""
    return [VehicleType(**row) for row in repository.list_vehicle_types()]


@router.get("/weather/current", response_model=Weather, summary="Dernière observation météo à Paris",
            responses=NOT_FOUND)
def current_weather(repository: Repository) -> Weather:
    """Dernière mesure Open-Meteo enregistrée par l'ETL (heure convertie en UTC)."""
    observation = repository.latest_weather()
    if observation is None:
        raise HTTPException(status_code=404, detail="Aucune observation météo enregistrée.")
    return Weather(**observation)


@router.get("/ingestions", response_model=list[IngestionRun], summary="Dernières exécutions du pipeline")
def ingestion_runs(repository: Repository,
                   limit: Annotated[int, Query(ge=1, le=500)] = 20) -> list[IngestionRun]:
    """Journal des collectes, de la plus récente à la plus ancienne : statut
    (``success`` / ``partial`` / ``failed``), durée et compteurs de qualité des données."""
    return [IngestionRun(**row) for row in repository.list_runs(limit)]


@router.get("/ingestions/latest", response_model=IngestionRun, summary="Dernière ingestion réussie",
            responses=NOT_FOUND)
def latest_ingestion(repository: Repository) -> IngestionRun:
    """Dernière collecte réussie : sert à afficher la date de dernière mise à jour."""
    run = repository.latest_run(successful_only=True)
    if run is None:
        raise HTTPException(status_code=404, detail="Aucune ingestion réussie pour le moment.")
    return IngestionRun(**run)
