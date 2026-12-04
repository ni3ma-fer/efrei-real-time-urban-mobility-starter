"""Métriques Prometheus exposées sur ``/metrics``.

- Métriques HTTP (middleware) : nombre de requêtes, latence, erreurs.
- Métriques métier/techniques calculées à chaque scrape (collector) :
  fraîcheur de la dernière ingestion, taille de la flotte, état PostgreSQL et
  état de chaque nœud Cassandra vu par le driver.

Un registre dédié par application évite les doublons d'enregistrement (tests).
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from typing import Any

from prometheus_client import CollectorRegistry, Counter, Histogram
from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)


class HttpMetrics:
    def __init__(self, registry: CollectorRegistry) -> None:
        self.requests = Counter(
            "mobility_http_requests_total", "Requêtes HTTP traitées par l'API",
            ["method", "path", "status"], registry=registry,
        )
        self.latency = Histogram(
            "mobility_http_request_duration_seconds", "Durée de traitement des requêtes HTTP",
            ["method", "path"], registry=registry,
            buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
        )


class MetricsMiddleware(BaseHTTPMiddleware):
    """Mesure chaque requête. Le chemin est le *template* de route (cardinalité bornée)."""

    def __init__(self, app: Any, metrics: HttpMetrics) -> None:
        super().__init__(app)
        self.metrics = metrics

    async def dispatch(self, request: Request, call_next: Callable[[Request], Any]) -> Response:
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", None) or "unmatched"
            if path != "/metrics":
                self.metrics.requests.labels(request.method, path, str(status)).inc()
                self.metrics.latency.labels(request.method, path).observe(time.perf_counter() - start)


class MobilityCollector(Collector):
    """Calcule les jauges à partir des stockages au moment du scrape Prometheus."""

    def __init__(self, repository: Any, cassandra_provider: Any, clock: Callable[[], float] = time.time) -> None:
        self.repository = repository
        self.cassandra_provider = cassandra_provider
        self.clock = clock

    def collect(self) -> Iterator[Metric]:
        postgres_up = GaugeMetricFamily("mobility_postgres_up", "1 si PostgreSQL répond")
        last_ts = GaugeMetricFamily("mobility_last_ingestion_timestamp_seconds",
                                    "Horodatage (epoch) du dernier snapshot ingéré avec succès")
        age = GaugeMetricFamily("mobility_last_ingestion_age_seconds", "Âge du dernier snapshot ingéré")
        last_status = GaugeMetricFamily("mobility_last_ingestion_success",
                                        "1 si la dernière exécution ETL a réussi (success/partial)")
        loaded = GaugeMetricFamily("mobility_last_ingestion_vehicles_loaded", "Véhicules chargés au dernier run")
        fleet = GaugeMetricFamily("mobility_fleet_vehicles", "Véhicules par catégorie (dernier snapshot)",
                                  labels=["category"])
        battery = GaugeMetricFamily("mobility_fleet_avg_battery_pct", "Batterie moyenne de la flotte (%)")

        try:
            self.repository.ping()
            postgres_up.add_metric([], 1)
            run = self.repository.latest_run()
            ok_run = self.repository.latest_run(successful_only=True)
            if run is not None:
                last_status.add_metric([], 1 if run["status"] in ("success", "partial") else 0)
            if ok_run is not None and ok_run.get("snapshot_ts"):
                ts = ok_run["snapshot_ts"].timestamp()
                last_ts.add_metric([], ts)
                age.add_metric([], max(0.0, self.clock() - ts))
                loaded.add_metric([], ok_run.get("vehicles_loaded") or 0)
            history = self.repository.fleet_history(limit=1)
            if history:
                snap = history[-1]
                for category in ("total", "available", "critical", "disabled", "reserved"):
                    fleet.add_metric([category], snap.get(f"{category}_vehicles") or 0)
                if snap.get("avg_battery_pct") is not None:
                    battery.add_metric([], snap["avg_battery_pct"])
        except Exception as exc:  # noqa: BLE001 - un scrape ne doit jamais échouer
            logger.warning("Collecte des métriques PostgreSQL impossible : %s", exc)
            postgres_up.add_metric([], 0)

        yield from (postgres_up, last_ts, age, last_status, loaded, fleet, battery)
        yield from self._cassandra_metrics()

    def _cassandra_metrics(self) -> Iterator[Metric]:
        enabled = GaugeMetricFamily("mobility_cassandra_enabled", "1 si l'API est configurée avec Cassandra")
        connected = GaugeMetricFamily("mobility_cassandra_connected", "1 si l'API a une session Cassandra")
        nodes = GaugeMetricFamily("mobility_cassandra_node_up", "État de chaque nœud Cassandra (driver)",
                                  labels=["address", "datacenter", "rack"])
        enabled.add_metric([], 1 if self.cassandra_provider.enabled else 0)
        store = self.cassandra_provider.get() if self.cassandra_provider.enabled else None
        connected.add_metric([], 1 if store is not None else 0)
        if store is not None:
            for node in store.node_status():
                nodes.add_metric([node["address"], str(node["datacenter"]), str(node["rack"])],
                                 1 if node["is_up"] else 0)
        yield from (enabled, connected, nodes)
