"""Health checks, gestion des erreurs base de données et métriques Prometheus."""
from sqlalchemy import create_engine

from mobility.storage.postgres import PostgresRepository
from tests.api.conftest import FakeStore, build_client


def test_root(client):
    assert client.get("/").json()["docs"] == "/docs"


def test_liveness(client):
    assert client.get("/api/health/live").json() == {"status": "alive"}


def test_health_ok_without_cassandra(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["postgres"] == "ok"
    assert body["cassandra"] == "disabled"
    assert body["last_ingestion_status"] == "success"
    assert body["last_ingestion_at"].startswith("2026-12-04T09:30:00")


def test_health_with_cassandra(client_with_cassandra):
    assert client_with_cassandra.get("/api/health").json()["cassandra"] == "ok"


def test_health_degraded_when_cassandra_down(loaded_repository, settings):
    with build_client(loaded_repository, settings, connect_error=True) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "degraded"


def _broken_repository():
    # Port fermé : toute connexion échoue immédiatement.
    engine = create_engine("postgresql+psycopg://u:p@127.0.0.1:1/db", connect_args={"connect_timeout": 1})
    return PostgresRepository(engine)


def test_health_down_returns_503_when_postgres_unreachable(settings):
    with build_client(_broken_repository(), settings) as client:
        response = client.get("/api/health")
        assert response.status_code == 503
        assert response.json()["status"] == "down"
        # Les endpoints de données renvoient une erreur propre, sans trace interne.
        data = client.get("/api/kpis")
        assert data.status_code == 503
        assert data.json() == {"detail": "Base de données indisponible."}
        assert "mobility_postgres_up 0.0" in client.get("/metrics").text


def test_metrics_exposes_http_business_and_cassandra_gauges(loaded_repository, settings):
    with build_client(loaded_repository, settings, store=FakeStore()) as client:
        client.get("/api/kpis")
        client.get("/api/vehicles/unknown")
        text = client.get("/metrics").text
    assert 'mobility_http_requests_total{method="GET",path="/api/kpis",status="200"} 1.0' in text
    assert 'path="/api/vehicles/{bike_id}",status="404"' in text
    assert "mobility_http_request_duration_seconds_bucket" in text
    assert "mobility_postgres_up 1.0" in text
    assert "mobility_last_ingestion_success 1.0" in text
    assert "mobility_last_ingestion_vehicles_loaded 6.0" in text
    assert 'mobility_fleet_vehicles{category="critical"} 2.0' in text
    assert "mobility_cassandra_connected 1.0" in text
    assert 'mobility_cassandra_node_up{address="10.42.0.11",datacenter="datacenter1",rack="rack1"} 0.0' in text


def test_metrics_on_empty_database(repository, settings):
    with build_client(repository, settings) as client:
        text = client.get("/metrics").text
    assert "mobility_postgres_up 1.0" in text
    # Base vide : la jauge est déclarée (HELP/TYPE) mais n'a aucune valeur.
    value_lines = [line for line in text.splitlines() if line.startswith("mobility_last_ingestion_timestamp_seconds")]
    assert value_lines == []


def test_openapi_documents_endpoints(client):
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/api/health", "/api/kpis", "/api/vehicles", "/api/vehicles/{bike_id}",
                 "/api/history/fleet", "/api/stats/battery", "/api/weather/current"):
        assert path in paths
