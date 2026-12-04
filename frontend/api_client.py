"""Client HTTP de l'API Urban Mobility.

Le dashboard n'accède jamais aux bases : toutes les données passent par ici.
L'URL de l'API vient de ``API_URL`` (``http://api:8000`` dans Kubernetes et docker-compose).
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Any

import requests

DEFAULT_API_URL = "http://localhost:8000"


class ApiError(RuntimeError):
    """L'API est injoignable ou a renvoyé une erreur ; le message est affichable tel quel."""


class MobilityApiClient:
    def __init__(self, base_url: str | None = None, timeout: float = 15.0,
                 session: requests.Session | None = None) -> None:
        self.base_url = (base_url or os.getenv("API_URL", DEFAULT_API_URL)).rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()

    def _get(self, path: str, params: dict[str, Any] | None = None, allow_404: bool = False) -> Any:
        url = f"{self.base_url}{path}"
        try:
            response = self.session.get(url, params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise ApiError(f"API injoignable ({self.base_url}) : {exc.__class__.__name__}") from exc
        if allow_404 and response.status_code == 404:
            return None
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise ApiError(f"Erreur API {response.status_code} sur {path} : {detail}")
        try:
            return response.json()
        except ValueError as exc:
            raise ApiError(f"Réponse non JSON sur {path}") from exc

    # ------------------------------------------------------------------ santé
    def health(self) -> dict[str, Any]:
        """État de l'API ; ne lève pas d'erreur si l'API répond 503 (base indisponible)."""
        try:
            response = self.session.get(f"{self.base_url}/api/health", timeout=self.timeout)
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            raise ApiError(f"API injoignable ({self.base_url})") from exc

    # ------------------------------------------------------------- données
    def kpis(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._get("/api/kpis", params)

    def vehicles(self, params: dict[str, Any], page_size: int = 5000, max_items: int = 20000) -> list[dict[str, Any]]:
        """Tous les véhicules correspondant aux filtres (pagination automatique)."""
        items: list[dict[str, Any]] = []
        offset = 0
        while offset < max_items:
            page = self._get("/api/vehicles", {**params, "limit": page_size, "offset": offset})
            items.extend(page["items"])
            offset += page_size
            if offset >= page["total"]:
                break
        return items

    def critical_vehicles(self) -> list[dict[str, Any]]:
        return self._get("/api/vehicles/critical")["items"]

    def vehicle(self, bike_id: str, history_limit: int = 48) -> dict[str, Any] | None:
        return self._get(f"/api/vehicles/{bike_id}", {"history_limit": history_limit}, allow_404=True)

    def battery_stats(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._get("/api/stats/battery", params)

    def range_stats(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._get("/api/stats/range", params)

    def status_stats(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        return self._get("/api/stats/status", params)

    def fleet_history(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        body = self._get("/api/history/fleet", {"start": start.isoformat(), "end": end.isoformat()})
        return body["points"]

    def vehicle_types(self) -> list[dict[str, Any]]:
        return self._get("/api/vehicle-types")

    def weather(self) -> dict[str, Any] | None:
        return self._get("/api/weather/current", allow_404=True)

    def ingestions(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._get("/api/ingestions", {"limit": limit})
