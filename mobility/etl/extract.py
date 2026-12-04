"""Étape EXTRACT : collecte Dott GBFS et Open-Meteo.

Réutilise les clients du starter kit (``starter.api``) et ajoute :
- des reprises avec attente croissante en cas d'erreur réseau ou de réponse invalide ;
- la récupération de ``last_updated`` (fraîcheur du flux) et du référentiel ``vehicle_types`` ;
- une météo optionnelle : son indisponibilité n'empêche pas l'ingestion des véhicules.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, TypeVar

from starter.api import dott_api, weather_api

logger = logging.getLogger(__name__)

T = TypeVar("T")


class ExtractionError(RuntimeError):
    """La source principale (véhicules Dott) est inexploitable après toutes les tentatives."""


@dataclass
class RawSnapshot:
    """Données brutes d'une collecte, avant nettoyage."""

    fetched_at: datetime
    vehicles: list[dict[str, Any]]
    feed_last_updated: int | None = None
    vehicle_types: list[dict[str, Any]] = field(default_factory=list)
    weather: dict[str, Any] | None = None


def with_retries(
    func: Callable[[], T],
    *,
    retries: int,
    backoff_seconds: float,
    retry_on: tuple[type[BaseException], ...],
    sleep: Callable[[float], None] = time.sleep,
    label: str = "appel",
) -> T:
    """Exécute ``func`` jusqu'à ``retries`` fois (attente linéaire croissante entre deux essais)."""
    attempts = max(1, retries)
    last_error: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except retry_on as exc:  # noqa: PERF203 - boucle de reprise volontaire
            last_error = exc
            logger.warning("%s : échec tentative %d/%d (%s)", label, attempt, attempts, exc)
            if attempt < attempts:
                sleep(backoff_seconds * attempt)
    assert last_error is not None
    raise last_error


class Extractor:
    """Collecte une photographie complète des sources."""

    def __init__(
        self,
        *,
        latitude: float,
        longitude: float,
        timeout: int = 20,
        retries: int = 3,
        backoff_seconds: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.latitude = latitude
        self.longitude = longitude
        self.timeout = timeout
        self.retries = retries
        self.backoff_seconds = backoff_seconds
        self._sleep = sleep
        self._clock = clock

    def _retry(self, func: Callable[[], T], retry_on: tuple[type[BaseException], ...], label: str) -> T:
        return with_retries(
            func,
            retries=self.retries,
            backoff_seconds=self.backoff_seconds,
            retry_on=retry_on,
            sleep=self._sleep,
            label=label,
        )

    def fetch_vehicles(self) -> tuple[list[dict[str, Any]], int | None]:
        """Retourne les véhicules et l'horodatage ``last_updated`` du flux ``free_bike_status``."""

        def _call() -> dict[str, Any]:
            return dott_api.get_feed("free_bike_status")

        try:
            payload = self._retry(_call, (dott_api.GBFSError,), "Dott free_bike_status")
        except dott_api.GBFSError as exc:
            raise ExtractionError(f"Flux véhicules Dott indisponible : {exc}") from exc

        data = payload.get("data")
        bikes = data.get("bikes") if isinstance(data, dict) else None
        if not isinstance(bikes, list):
            raise ExtractionError("Réponse Dott invalide : champ data.bikes absent ou non-liste.")
        last_updated = payload.get("last_updated")
        return bikes, last_updated if isinstance(last_updated, int) else None

    def fetch_vehicle_types(self) -> list[dict[str, Any]]:
        """Référentiel des types de véhicules (optionnel : liste vide si indisponible)."""
        try:
            payload = self._retry(
                lambda: dott_api.get_feed("vehicle_types"), (dott_api.GBFSError,), "Dott vehicle_types"
            )
        except dott_api.GBFSError as exc:
            logger.warning("Référentiel vehicle_types indisponible, ignoré : %s", exc)
            return []
        data = payload.get("data")
        types = data.get("vehicle_types") if isinstance(data, dict) else None
        return types if isinstance(types, list) else []

    def fetch_weather(self) -> dict[str, Any] | None:
        """Conditions météo actuelles à Paris (``None`` si Open-Meteo est indisponible)."""
        try:
            payload = self._retry(
                lambda: weather_api.get_current_weather(self.latitude, self.longitude, timeout=self.timeout),
                (weather_api.WeatherAPIError,),
                "Open-Meteo",
            )
        except weather_api.WeatherAPIError as exc:
            logger.warning("Météo indisponible, snapshot enregistré sans enrichissement : %s", exc)
            return None
        return payload.get("current")

    def extract(self) -> RawSnapshot:
        """Collecte complète. Lève :class:`ExtractionError` si les véhicules sont inaccessibles."""
        fetched_at = self._clock()
        vehicles, last_updated = self.fetch_vehicles()
        snapshot = RawSnapshot(
            fetched_at=fetched_at,
            vehicles=vehicles,
            feed_last_updated=last_updated,
            vehicle_types=self.fetch_vehicle_types(),
            weather=self.fetch_weather(),
        )
        logger.info(
            "Extraction : %d véhicules, %d types, météo=%s",
            len(snapshot.vehicles),
            len(snapshot.vehicle_types),
            "oui" if snapshot.weather else "non",
        )
        return snapshot
