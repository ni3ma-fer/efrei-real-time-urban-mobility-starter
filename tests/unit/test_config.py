"""Lecture de la configuration depuis l'environnement."""
import pytest

from mobility.config import Settings, load_settings
from mobility.logging_utils import setup_logging


def test_defaults(monkeypatch):
    for name in ("POSTGRES_HOST", "POSTGRES_PASSWORD", "DATABASE_URL", "CASSANDRA_HOSTS",
                 "CASSANDRA_REPLICATION_FACTOR", "CASSANDRA_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings(use_dotenv=False)
    assert settings.cassandra_replication_factor == 3
    assert settings.cassandra_hosts == ("localhost",)
    assert settings.cassandra_enabled is True
    assert settings.database_url.startswith("postgresql+psycopg://mobility:@localhost:5432/mobility")


def test_environment_overrides(monkeypatch):
    monkeypatch.setenv("POSTGRES_HOST", "postgres")
    monkeypatch.setenv("POSTGRES_PASSWORD", "s3cret")
    monkeypatch.setenv("CASSANDRA_HOSTS", "cassandra-0.cassandra, cassandra-1.cassandra,")
    monkeypatch.setenv("CASSANDRA_REPLICATION_FACTOR", "1")
    monkeypatch.setenv("CASSANDRA_ENABLED", "false")
    monkeypatch.setenv("WEATHER_LATITUDE", "48.9")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    settings = load_settings(use_dotenv=False)
    assert settings.cassandra_hosts == ("cassandra-0.cassandra", "cassandra-1.cassandra")
    assert settings.cassandra_replication_factor == 1
    assert settings.cassandra_enabled is False
    assert settings.weather_latitude == 48.9
    assert settings.log_level == "DEBUG"
    assert "@postgres:5432" in settings.database_url


def test_password_is_not_in_repr():
    assert "s3cret" not in repr(Settings(postgres_password="s3cret"))


def test_database_url_override():
    assert Settings(database_url_override="sqlite://").database_url == "sqlite://"


@pytest.mark.parametrize(("name", "value"), [("POSTGRES_PORT", "abc"), ("WEATHER_LONGITUDE", "east")])
def test_invalid_numbers_are_reported(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        load_settings(use_dotenv=False)


def test_setup_logging_is_idempotent():
    setup_logging("DEBUG")
    setup_logging("not-a-level")
