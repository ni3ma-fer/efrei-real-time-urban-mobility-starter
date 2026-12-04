"""Historique de la flotte : courbes d'évolution (batterie moyenne, véhicules critiques...)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from mobility.api.dependencies import Cassandra, Repository
from mobility.api.openapi import VALIDATION_ERRORS
from mobility.api.schemas import ErrorResponse, FleetHistory, FleetHistoryPoint

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/history", tags=["history"], responses=VALIDATION_ERRORS)


def _utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


@router.get("/fleet", response_model=FleetHistory, summary="Évolution des indicateurs de flotte",
            responses={503: {"model": ErrorResponse,
                             "description": "PostgreSQL, ou Cassandra si source=cassandra, indisponible"}})
def fleet_history(
    repository: Repository,
    cassandra: Cassandra,
    start: Annotated[datetime | None, Query(description="Début (ISO 8601). Défaut : 24 h avant `end`")] = None,
    end: Annotated[datetime | None, Query(description="Fin (ISO 8601). Défaut : maintenant")] = None,
    source: Annotated[Literal["postgres", "cassandra"], Query(description="Stockage interrogé")] = "postgres",
    limit: Annotated[int, Query(ge=1, le=10_000)] = 2000,
) -> FleetHistory:
    """Un point par snapshot ETL sur la période ``[start, end]``.

    ``source=postgres`` (défaut) lit la table d'agrégats ; ``source=cassandra``
    lit la table ``fleet_snapshots_by_day`` (partition par jour).
    """
    end_dt = _utc(end) or datetime.now(timezone.utc)
    start_dt = _utc(start) or end_dt - timedelta(hours=24)
    if start_dt > end_dt:
        raise HTTPException(status_code=422, detail="start doit être antérieur à end.")
    if end_dt - start_dt > timedelta(days=31):
        raise HTTPException(status_code=422, detail="La période demandée ne peut pas dépasser 31 jours.")

    if source == "cassandra":
        if cassandra is None:
            raise HTTPException(status_code=503, detail="Cassandra est indisponible.")
        rows = cassandra.fleet_history(start_dt, end_dt)[-limit:]
    else:
        rows = repository.fleet_history(start_dt, end_dt, limit=limit)
    return FleetHistory(source=source, points=[FleetHistoryPoint(**row) for row in rows])
