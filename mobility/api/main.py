"""Application FastAPI.

Lancement : ``uvicorn mobility.api.main:app --host 0.0.0.0 --port 8000``
Documentation interactive : ``/docs`` (Swagger) et ``/redoc``.
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import Response

from mobility import __version__
from mobility.api.dependencies import CassandraProvider
from mobility.api.metrics import HttpMetrics, MetricsMiddleware, MobilityCollector
from mobility.api.openapi import CONTACT, DESCRIPTION, SWAGGER_UI_PARAMETERS, TAGS_METADATA
from mobility.api.routers import health, history, reference, stats, vehicles
from mobility.config import Settings, get_settings
from mobility.logging_utils import setup_logging
from mobility.storage.cassandra import CassandraStore
from mobility.storage.postgres import PostgresRepository

logger = logging.getLogger(__name__)

def create_app(
    repository: PostgresRepository | None = None,
    cassandra_connect: Callable[[], CassandraStore] | None = None,
    settings: Settings | None = None,
    init_schema: bool = True,
) -> FastAPI:
    """Fabrique l'application. Les dépendances sont injectables pour les tests."""
    settings = settings or get_settings()
    repository = repository or PostgresRepository.from_url(settings.database_url)
    if cassandra_connect is None and settings.cassandra_enabled:  # pragma: no cover - cluster réel
        def cassandra_connect() -> CassandraStore:
            return CassandraStore.connect(settings)
    provider = CassandraProvider(cassandra_connect)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if init_schema:
            try:
                repository.create_schema()
            except SQLAlchemyError as exc:  # la readiness restera en 503 tant que la base est absente
                logger.error("Création du schéma PostgreSQL impossible au démarrage : %s", exc)
        try:
            yield
        finally:  # fermeture de la session Cassandra même si l'arrêt est interrompu
            provider.close()

    app = FastAPI(
        title="Urban Mobility Intelligence API",
        version=__version__,
        summary="Supervision temps réel de la flotte Dott à Paris",
        description=DESCRIPTION,
        contact=CONTACT,
        openapi_tags=TAGS_METADATA,
        swagger_ui_parameters=SWAGGER_UI_PARAMETERS,
        lifespan=lifespan,
    )
    app.state.repository = repository
    app.state.cassandra = provider

    registry = CollectorRegistry()
    registry.register(MobilityCollector(repository, provider))
    app.add_middleware(MetricsMiddleware, metrics=HttpMetrics(registry))
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.error("Erreur base de données : %s", exc)
        return JSONResponse(status_code=503, content={"detail": "Base de données indisponible."})

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/", tags=["health"], summary="Informations sur l'API")
    def root() -> dict[str, str]:
        return {"name": "Urban Mobility Intelligence API", "version": __version__, "docs": "/docs"}

    for module in (health, vehicles, stats, history, reference):
        app.include_router(module.router)
    return app


def _build_default_app() -> FastAPI:  # pragma: no cover - point d'entrée uvicorn
    settings = get_settings()
    setup_logging(settings.log_level)
    return create_app(settings=settings)


def __getattr__(name: str) -> FastAPI:  # pragma: no cover
    """``mobility.api.main:app`` est construit à la demande (import sans effet de bord en test)."""
    if name == "app":
        application = _build_default_app()
        globals()["app"] = application
        return application
    raise AttributeError(name)
