"""Configuration lue depuis les variables d'environnement.

Toutes les valeurs ont un défaut adapté au développement local (docker-compose).
En Kubernetes, les valeurs non sensibles viennent d'une ConfigMap et le mot de
passe PostgreSQL d'un Secret : aucune valeur secrète n'est écrite dans le code.
La liste complète est documentée dans docs/configuration.md.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"La variable {name} doit être un entier (reçu: {raw!r}).") from exc


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"La variable {name} doit être un nombre (reçu: {raw!r}).") from exc


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: str) -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    """Paramètres de l'application (immutables)."""

    app_env: str = "development"
    log_level: str = "INFO"

    # Sources de données (les URL sont définies dans les clients starter.api)
    weather_latitude: float = 48.8566
    weather_longitude: float = 2.3522
    http_timeout_seconds: int = 20
    http_max_retries: int = 3
    http_backoff_seconds: float = 2.0

    # PostgreSQL : état courant, référentiels, agrégats
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "mobility"
    postgres_user: str = "mobility"
    postgres_password: str = field(default="", repr=False)
    database_url_override: str | None = field(default=None, repr=False)

    # Cassandra : snapshots historiques
    cassandra_enabled: bool = True
    cassandra_hosts: tuple[str, ...] = ("localhost",)
    cassandra_port: int = 9042
    cassandra_keyspace: str = "mobility"
    cassandra_datacenter: str = "datacenter1"
    cassandra_replication_factor: int = 3
    cassandra_write_consistency: str = "LOCAL_QUORUM"
    cassandra_read_consistency: str = "LOCAL_ONE"
    cassandra_snapshot_ttl_seconds: int = 7 * 24 * 3600

    # Pipeline
    etl_interval_seconds: int = 300

    @property
    def database_url(self) -> str:
        """URL SQLAlchemy. ``DATABASE_URL`` permet de la surcharger (ex. SQLite en test)."""
        if self.database_url_override:
            return self.database_url_override
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


def load_settings(use_dotenv: bool = True) -> Settings:
    """Construit les paramètres à partir de l'environnement.

    ``use_dotenv`` complète l'environnement avec un ``.env`` local (développement) ;
    les variables déjà définies restent prioritaires. Les tests le désactivent pour
    ne pas dépendre de la machine.
    """
    if use_dotenv:
        load_dotenv(override=False)
    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        weather_latitude=_env_float("WEATHER_LATITUDE", 48.8566),
        weather_longitude=_env_float("WEATHER_LONGITUDE", 2.3522),
        http_timeout_seconds=_env_int("HTTP_TIMEOUT_SECONDS", 20),
        http_max_retries=_env_int("HTTP_MAX_RETRIES", 3),
        http_backoff_seconds=_env_float("HTTP_BACKOFF_SECONDS", 2.0),
        postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
        postgres_port=_env_int("POSTGRES_PORT", 5432),
        postgres_db=os.getenv("POSTGRES_DB", "mobility"),
        postgres_user=os.getenv("POSTGRES_USER", "mobility"),
        postgres_password=os.getenv("POSTGRES_PASSWORD", ""),
        database_url_override=os.getenv("DATABASE_URL") or None,
        cassandra_enabled=_env_bool("CASSANDRA_ENABLED", True),
        cassandra_hosts=tuple(_env_list("CASSANDRA_HOSTS", "localhost")),
        cassandra_port=_env_int("CASSANDRA_PORT", 9042),
        cassandra_keyspace=os.getenv("CASSANDRA_KEYSPACE", "mobility"),
        cassandra_datacenter=os.getenv("CASSANDRA_DATACENTER", "datacenter1"),
        cassandra_replication_factor=_env_int("CASSANDRA_REPLICATION_FACTOR", 3),
        cassandra_write_consistency=os.getenv("CASSANDRA_WRITE_CONSISTENCY", "LOCAL_QUORUM").upper(),
        cassandra_read_consistency=os.getenv("CASSANDRA_READ_CONSISTENCY", "LOCAL_ONE").upper(),
        cassandra_snapshot_ttl_seconds=_env_int("CASSANDRA_SNAPSHOT_TTL_SECONDS", 7 * 24 * 3600),
        etl_interval_seconds=_env_int("ETL_INTERVAL_SECONDS", 300),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Paramètres mis en cache pour la durée du processus."""
    return load_settings()
