# API REST (FastAPI)

Code : [`mobility/api/`](../mobility/api) · Tests : [`tests/api/`](../tests/api)

```bash
uvicorn mobility.api.main:app --host 0.0.0.0 --port 8000
```

## Documentation Swagger / OpenAPI

FastAPI génère la spécification **OpenAPI 3.1** à partir du code (routes, paramètres typés, modèles Pydantic). Elle ne peut donc pas diverger de l'implémentation.

| URL | Contenu |
|---|---|
| `/docs` | **Swagger UI** : liste des endpoints par domaine, paramètres, modèles de réponse avec exemples réels, bouton *Try it out* pour appeler l'API depuis le navigateur |
| `/redoc` | ReDoc : même contenu en lecture seule, plus lisible pour une revue |
| `/openapi.json` | spécification brute (import Postman, génération de client) |
| [`docs/openapi.json`](openapi.json) | copie versionnée de la spécification, lisible sans lancer l'API (ex. coller dans https://editor.swagger.io) |

Ce que contient la spécification :

- une description générale avec les règles métier (seuils de batterie, règle de disponibilité), la syntaxe des filtres et le format des erreurs ;
- 5 groupes décrits : `vehicles`, `stats`, `history`, `reference`, `health` ;
- pour chaque endpoint : résumé, description, bornes des paramètres (ex. `min_battery` entre 0 et 100), réponses d'erreur possibles (404, 422, 503) avec exemple ;
- des exemples de réponse tirés de données réelles (relevé du 04/12/2026) pour la santé, les véhicules, les KPI, la météo et les ingestions.

Les métadonnées (description, groupes, options de Swagger UI, erreurs communes) sont dans [`mobility/api/openapi.py`](../mobility/api/openapi.py), les exemples dans [`mobility/api/schemas.py`](../mobility/api/schemas.py).

Mettre à jour la copie versionnée après une modification de l'API :

```bash
python scripts/export_openapi.py
```

## Endpoints

| Méthode et chemin | Rôle | Usage dashboard |
|---|---|---|
| `GET /api/health/live` | liveness : le processus répond (aucune base consultée) | `livenessProbe` |
| `GET /api/health` | readiness : état PostgreSQL / Cassandra, dernière ingestion. **503** si PostgreSQL est injoignable | `readinessProbe`, bandeau d'état |
| `GET /api/kpis` | 7 KPI du cahier des charges + taux de disponibilité + date de dernière ingestion | cartes KPI |
| `GET /api/vehicles` | véhicules de l'état courant, filtrés, paginés (`limit` ≤ 10 000, `offset`) | carte, tableau |
| `GET /api/vehicles/critical` | véhicules < 20 %, du plus déchargé au moins déchargé | cas d'usage « batterie < 20 % » |
| `GET /api/vehicles/{bike_id}` | fiche : état courant + `history_limit` derniers snapshots (Cassandra) | fiche au clic sur la carte |
| `GET /api/stats/battery` | histogramme par tranche de 10 % + comptage critique/faible/correct | graphique batterie |
| `GET /api/stats/range` | distribution des autonomies par tranche de 10 km | graphique autonomie |
| `GET /api/stats/status` | répartition disponible / réservé / désactivé | graphique statuts |
| `GET /api/history/fleet` | un point par snapshot sur `[start, end]` (défaut : 24 h ; max 31 jours) ; `source=postgres\|cassandra` | évolution batterie moyenne et nb critiques |
| `GET /api/vehicle-types` | référentiel des types | options du filtre type |
| `GET /api/weather/current` | dernière observation météo | bandeau météo |
| `GET /api/ingestions` | journal des exécutions ETL (statut, durée, rejets) | onglet qualité |
| `GET /api/ingestions/latest` | dernière ingestion réussie | « dernière mise à jour » |
| `GET /metrics` | métriques Prometheus (hors OpenAPI) | supervision |

## Filtres

Communs à `/api/vehicles`, `/api/kpis` et `/api/stats/*`, combinés en ET logique :

| Paramètre | Type | Exemple |
|---|---|---|
| `min_battery`, `max_battery` | 0–100 (%) | `max_battery=19.9` |
| `min_range_km`, `max_range_km` | ≥ 0 | `min_range_km=10` |
| `available` | booléen | `available=true` |
| `vehicle_type` | répétable | `vehicle_type=dott_bicycle` |
| `battery_level` | répétable : `critical`, `low`, `ok`, `unknown` | `battery_level=critical&battery_level=low` |
| `status` | répétable : `available`, `reserved`, `disabled` | `status=disabled` |

Exemples :

```bash
curl "http://localhost:8000/api/vehicles?battery_level=critical&available=true&limit=50"
curl "http://localhost:8000/api/kpis?min_range_km=20"
curl "http://localhost:8000/api/history/fleet?start=2026-12-04T00:00:00Z&end=2026-12-04T23:59:59Z"
```

## Erreurs

Toutes les erreurs ont la forme `{"detail": "message"}` :

| Code | Cas |
|---|---|
| 404 | véhicule absent du dernier snapshot, pas encore de météo ni d'ingestion |
| 422 | paramètre hors bornes, `min_* > max_*`, valeur de liste inconnue, période inversée ou > 31 jours |
| 503 | PostgreSQL injoignable (sans trace interne dans la réponse), ou `source=cassandra` alors que Cassandra est indisponible |

## Métriques exposées sur `/metrics`

| Métrique | Type | Utilité |
|---|---|---|
| `mobility_http_requests_total{method,path,status}` | counter | débit et taux d'erreur (le `path` est le modèle de route, ex. `/api/vehicles/{bike_id}`, pour borner la cardinalité) |
| `mobility_http_request_duration_seconds` | histogram | latence (p50/p95) |
| `mobility_postgres_up` | gauge | base joignable |
| `mobility_cassandra_connected`, `mobility_cassandra_node_up{address}` | gauge | état de chaque nœud Cassandra vu par le driver |
| `mobility_last_ingestion_timestamp_seconds`, `mobility_last_ingestion_age_seconds`, `mobility_last_ingestion_success` | gauge | fraîcheur et santé du pipeline |
| `mobility_fleet_vehicles{category}`, `mobility_fleet_avg_battery_pct` | gauge | taille de la flotte, critiques, batterie moyenne |

Les jauges sont calculées au moment du scrape (collector Prometheus) : pas d'état en mémoire, donc des valeurs identiques quel que soit le pod interrogé.
