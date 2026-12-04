"""Point d'entrée du pipeline : ``python -m mobility.etl [--once | --loop]``.

- ``--once`` (défaut) : une collecte puis sortie. Utilisé par le CronJob Kubernetes.
  Code retour 0 si succès/partiel, 1 si échec (visible dans l'état du Job).
- ``--loop`` : collecte toutes les ``ETL_INTERVAL_SECONDS`` (docker-compose local).
"""
from __future__ import annotations

import argparse
import logging
import time

from mobility.config import Settings, get_settings
from mobility.etl.extract import Extractor
from mobility.etl.pipeline import run_once
from mobility.logging_utils import setup_logging
from mobility.storage.cassandra import CassandraStore
from mobility.storage.postgres import PostgresRepository

logger = logging.getLogger("mobility.etl")


def build_extractor(settings: Settings) -> Extractor:
    return Extractor(
        latitude=settings.weather_latitude,
        longitude=settings.weather_longitude,
        timeout=settings.http_timeout_seconds,
        retries=settings.http_max_retries,
        backoff_seconds=settings.http_backoff_seconds,
    )


def connect_cassandra(settings: Settings) -> CassandraStore | None:  # pragma: no cover - cluster réel
    """Connexion Cassandra optionnelle : son absence dégrade l'exécution en ``partial``."""
    if not settings.cassandra_enabled:
        logger.info("Cassandra désactivé (CASSANDRA_ENABLED=false).")
        return None
    try:
        store = CassandraStore.connect(settings)
        store.ensure_schema(settings.cassandra_datacenter, settings.cassandra_replication_factor)
        return store
    except Exception as exc:  # noqa: BLE001
        logger.error("Cassandra injoignable, historique non écrit pour cette exécution : %s", exc)
        return None


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - testé par l'exécution réelle
    parser = argparse.ArgumentParser(description="Pipeline ETL Urban Mobility")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="une seule collecte (défaut)")
    mode.add_argument("--loop", action="store_true", help="collecte périodique")
    args = parser.parse_args(argv)

    settings = get_settings()
    setup_logging(settings.log_level)
    postgres = PostgresRepository.from_url(settings.database_url)
    postgres.create_schema()
    extractor = build_extractor(settings)

    if not args.loop:
        cassandra = connect_cassandra(settings)
        try:
            result = run_once(extractor, postgres, cassandra)
        finally:
            if cassandra:
                cassandra.close()
        return 1 if result.status == "failed" else 0

    cassandra = connect_cassandra(settings)
    while True:
        if cassandra is None:
            cassandra = connect_cassandra(settings)
        run_once(extractor, postgres, cassandra)
        logger.info("Prochaine collecte dans %ss", settings.etl_interval_seconds)
        time.sleep(settings.etl_interval_seconds)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
