"""Health checks : liveness (processus vivant) et readiness (dépendances joignables)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Request, Response

from mobility import __version__
from mobility.api.dependencies import Repository
from mobility.api.schemas import HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("/live", summary="Liveness : le processus répond")
def live() -> dict[str, str]:
    """Utilisé par la ``livenessProbe`` Kubernetes : ne dépend d'aucune base."""
    return {"status": "alive"}


@router.get("", response_model=HealthResponse, summary="Readiness : état des dépendances",
            responses={503: {"model": HealthResponse, "description": "PostgreSQL injoignable"}})
def health(request: Request, response: Response, repository: Repository) -> HealthResponse:
    """État global. Renvoie **503** si PostgreSQL est injoignable (``readinessProbe``).

    Cassandra n'est pas bloquant : s'il est indisponible, le statut passe à
    ``degraded`` mais l'API reste servie (seul l'historique détaillé manque).
    """
    provider = request.app.state.cassandra
    postgres_state, last_run = "ok", None
    try:
        repository.ping()
        last_run = repository.latest_run()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Health check PostgreSQL en échec : %s", exc)
        postgres_state = "error"

    if not provider.enabled:
        cassandra_state = "disabled"
    else:
        cassandra_state = "ok" if provider.get() is not None else "error"

    if postgres_state == "error":
        status = "down"
        response.status_code = 503
    elif cassandra_state == "error":
        status = "degraded"
    else:
        status = "ok"

    return HealthResponse(
        status=status,
        version=__version__,
        postgres=postgres_state,
        cassandra=cassandra_state,
        last_ingestion_at=last_run.get("snapshot_ts") if last_run else None,
        last_ingestion_status=last_run.get("status") if last_run else None,
    )
