"""Orchestration d'une exécution ETL.

Stratégie d'alimentation des deux bases (détaillée dans docs/data-pipeline.md) :

1. une ligne ``ingestion_runs`` est ouverte (statut ``running``) ;
2. extraction puis transformation ;
3. PostgreSQL : remplacement de l'état courant, upsert du référentiel et de la
   météo, insertion de l'agrégat du snapshot — la source de vérité du dashboard ;
4. Cassandra : écriture de l'historique détaillé (une ligne par véhicule) et de
   l'agrégat. Un échec Cassandra n'annule pas PostgreSQL : l'exécution passe en
   ``partial`` et l'erreur est journalisée ;
5. la ligne ``ingestion_runs`` est fermée avec les compteurs de qualité.

Il n'existe pas de réplication native PostgreSQL -> Cassandra : c'est le
pipeline qui alimente explicitement les deux stockages à partir du même snapshot.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from mobility.domain.kpis import compute_fleet_kpis
from mobility.etl.extract import Extractor
from mobility.etl.transform import QualityReport, transform_vehicle_types, transform_vehicles, transform_weather
from mobility.storage.cassandra import CassandraStore
from mobility.storage.postgres import PostgresRepository

logger = logging.getLogger(__name__)


@dataclass
class RunResult:
    """Résumé d'une exécution, renvoyé au point d'entrée et journalisé."""

    run_id: int
    status: str
    snapshot_ts: datetime
    quality: QualityReport = field(default_factory=QualityReport)
    kpis: dict[str, Any] = field(default_factory=dict)
    cassandra_rows: int = 0
    error: str | None = None
    duration_seconds: float = 0.0


def run_once(
    extractor: Extractor,
    postgres: PostgresRepository,
    cassandra: CassandraStore | None,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    timer: Callable[[], float] = time.monotonic,
) -> RunResult:
    """Exécute une collecte complète et retourne son résultat (ne lève pas d'exception)."""
    started = timer()
    snapshot_ts = clock().replace(microsecond=0)
    run_id = postgres.start_run(snapshot_ts)
    result = RunResult(run_id=run_id, status="running", snapshot_ts=snapshot_ts)

    try:
        raw = extractor.extract()
        vehicles_df, quality = transform_vehicles(raw.vehicles, snapshot_ts)
        result.quality = quality
        rows = vehicles_df.to_dict("records")
        weather = transform_weather(raw.weather, raw.fetched_at)
        result.kpis = compute_fleet_kpis(rows)

        # --- PostgreSQL : état courant + agrégats (bloquant en cas d'échec)
        types = transform_vehicle_types(raw.vehicle_types)
        if types:
            postgres.upsert_vehicle_types(types, snapshot_ts)
        if weather:
            postgres.upsert_weather(weather, raw.fetched_at)
        postgres.replace_current_vehicles(rows)
        postgres.insert_fleet_snapshot(snapshot_ts, result.kpis, weather)
        result.status = "success"

        # --- Cassandra : historique (non bloquant)
        if cassandra is not None:
            try:
                result.cassandra_rows = cassandra.write_vehicle_snapshots(rows)
                cassandra.write_fleet_snapshot(snapshot_ts, result.kpis, weather)
            except Exception as exc:  # noqa: BLE001 - on journalise toute erreur du cluster
                logger.error("Écriture Cassandra en échec : %s", exc)
                result.status = "partial"
                result.error = f"Cassandra: {exc}"
        feed_updated = (
            datetime.fromtimestamp(raw.feed_last_updated, tz=timezone.utc) if raw.feed_last_updated else None
        )
    except Exception as exc:  # noqa: BLE001 - l'exécution est marquée en échec, jamais silencieuse
        logger.exception("Exécution ETL %s en échec", run_id)
        result.status = "failed"
        result.error = str(exc)
        feed_updated = None

    result.duration_seconds = round(timer() - started, 3)
    q = result.quality
    postgres.finish_run(
        run_id,
        finished_at=clock(),
        status=result.status,
        snapshot_ts=snapshot_ts if result.status != "failed" else None,
        feed_last_updated=feed_updated,
        vehicles_received=q.received,
        vehicles_loaded=q.loaded,
        rejected_missing_id=q.missing_id,
        rejected_duplicates=q.duplicates,
        rejected_coordinates=q.invalid_coordinates,
        invalid_battery=q.invalid_battery,
        invalid_range=q.invalid_range,
        cassandra_rows=result.cassandra_rows,
        duration_seconds=result.duration_seconds,
        error_message=(result.error or "")[:2000] or None,
    )
    logger.info("Exécution %s terminée : statut=%s, véhicules=%d, durée=%.1fs",
                run_id, result.status, q.loaded, result.duration_seconds)
    return result
