"""Métadonnées OpenAPI affichées dans Swagger UI (/docs) et ReDoc (/redoc)."""
from __future__ import annotations

from typing import Any

from mobility.api.schemas import ErrorResponse

DESCRIPTION = """
API de la plateforme **Real-Time Urban Mobility Intelligence** : supervision des vélos
électriques Dott à Paris, enrichie de la météo Open-Meteo.

Les données sont rafraîchies toutes les **5 minutes** par le pipeline ETL :
l'état courant est lu dans PostgreSQL, l'historique détaillé dans Cassandra.

### Règles métier

| Niveau de batterie | Seuil | Couleur dashboard |
|---|---|---|
| `critical` | < 20 % | rouge |
| `low` | 20 % à < 40 % | orange |
| `ok` | ≥ 40 % | vert |
| `unknown` | batterie absente ou invalide | gris |

Un véhicule est **disponible** s'il n'est ni désactivé ni réservé. Cette règle est une
estimation tirée des indicateurs GBFS, pas une garantie de disponibilité commerciale.

### Filtres

`/api/vehicles`, `/api/kpis` et `/api/stats/*` acceptent les mêmes filtres, combinés
en ET logique. Les paramètres de liste se répètent :
`?battery_level=critical&battery_level=low`.

### Erreurs

Toutes les erreurs ont la forme `{"detail": "message"}` : **404** ressource absente,
**422** paramètre invalide, **503** base de données indisponible.
"""

TAGS_METADATA: list[dict[str, Any]] = [
    {"name": "vehicles", "description": "État courant des véhicules (carte, tableau) et fiche de détail avec historique Cassandra."},
    {"name": "stats", "description": "KPI et répartitions (batterie, autonomie, statuts), recalculés selon les filtres."},
    {"name": "history", "description": "Évolution des indicateurs de flotte, un point par collecte ETL."},
    {"name": "reference", "description": "Référentiel des types de véhicules, météo, journal des exécutions du pipeline."},
    {"name": "health", "description": "Sondes Kubernetes : liveness (processus) et readiness (bases de données)."},
]

CONTACT = {
    "name": "Dépôt GitHub du projet",
    "url": "https://github.com/ni3ma-fer/efrei-real-time-urban-mobility-starter",
}

# Options de Swagger UI : modèles repliés, durée des requêtes affichée, filtre par tag.
SWAGGER_UI_PARAMETERS: dict[str, Any] = {
    "defaultModelsExpandDepth": 0,
    "displayRequestDuration": True,
    "filter": True,
    "tryItOutEnabled": True,
}

# Réponses d'erreur communes, documentées sur les routes qui lisent la base.
DATABASE_ERRORS: dict[int | str, dict[str, Any]] = {
    503: {
        "model": ErrorResponse,
        "description": "PostgreSQL indisponible",
        "content": {"application/json": {"example": {"detail": "Base de données indisponible."}}},
    },
}
VALIDATION_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {
        "model": ErrorResponse,
        "description": "Paramètre invalide",
        "content": {"application/json": {"example": {
            "detail": "min_battery doit être inférieur ou égal à max_battery."}}},
    },
}
NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Ressource introuvable"},
}
