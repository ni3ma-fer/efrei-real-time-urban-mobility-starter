# Conformité au cahier des charges

Suivi de chaque exigence du cahier des charges (version révisée du 04/12/2026). ✅ fait et vérifié · 🟡 en cours · ⬜ à faire.

## §2 Sujet et données

| Exigence | État | Preuve |
|---|---|---|
| Collecte Dott GBFS (identifiant, position, batterie, autonomie, statuts, date) | ✅ | [data-pipeline.md §1](data-pipeline.md), `mobility/etl/extract.py` |
| Collecte Open-Meteo (température, humidité, précipitations, vent) | ✅ | idem |
| Vérifier la structure réelle des réponses | ✅ | [data-pipeline.md §1](data-pipeline.md) (relevé du 04/12) |
| Gérer erreurs et indisponibilités | ✅ | reprises, sources optionnelles, statut `failed`/`partial` |
| Contrôler les valeurs manquantes, documenter les transformations | ✅ | [data-pipeline.md §3](data-pipeline.md), rapport de qualité par exécution |
| Collecte réelle (pas les données d'exemple) | ✅ | ETL branché sur les API publiques |

## §5.1 Collecte, ETL, stockage

| Exigence | État | Preuve |
|---|---|---|
| Exécution périodique | ✅ | `--loop` (compose) ; CronJob K8s toutes les 5 min (`k8s/base/etl-cronjob.yaml`) |
| Nettoyage : types, nulls, doublons, coordonnées, dates | ✅ | `transform.py`, `tests/unit/test_transform.py` |
| Batterie en %, autonomie en km | ✅ | `rules.normalize_battery_pct`, `rules.meters_to_km` |
| Erreurs réseau, réponses invalides | ✅ | `tests/unit/test_extract.py` |
| PostgreSQL + Cassandra, rôle de chaque base, stratégie d'alimentation | ✅ | [stockage.md](stockage.md), [data-pipeline.md §5](data-pipeline.md) |
| Règle de disponibilité explicitée, sans garantie commerciale | ✅ | [data-pipeline.md §4](data-pipeline.md) |

## §5.2 API

| Exigence | État | Preuve |
|---|---|---|
| API REST FastAPI | ✅ | `mobility/api/` |
| Données pour KPI, graphiques, filtres, carte | ✅ | [api.md](api.md) |
| Endpoints documentés, réponses cohérentes, gestion d'erreurs | ✅ | Swagger `/docs`, ReDoc `/redoc`, `docs/openapi.json` ; exemples réels ; 404/422/503 documentés |
| Paramètres de filtrage | ✅ | [api.md — Filtres](api.md#filtres) |
| Health check | ✅ | `/api/health`, `/api/health/live` |

## §5.3 Dashboard métier

| Exigence | État | Preuve |
|---|---|---|
| 7 KPI | ✅ | [dashboard.md — KPI](dashboard.md#7-kpi) |
| 5 graphiques | ✅ | 7 graphiques, onglet « Analyses » ([dashboard.md](dashboard.md#graphiques-onglet--analyses-)) |
| Carte (couleur batterie, fiche au clic) | ✅ | Folium ; fiche + historique Cassandra au clic ([dashboard.md — Carte](dashboard.md#carte)) |
| Filtres (batterie, autonomie, disponibilité, type, période) | ✅ | barre latérale ([dashboard.md — Filtres](dashboard.md#filtres-barre-latérale)) |
| Actualisation + date de dernière ingestion | ✅ | auto 1/5 min ou manuelle ; en-tête avec âge et indicateur de fraîcheur |
| Cas d'usage batterie < 20 % | ✅ | onglet « Véhicules critiques » + export CSV ; interrupteur qui filtre toute la page |

## §5.4 Tests et SonarQube

| Exigence | État | Preuve |
|---|---|---|
| Tests ETL, règles métier, API, comportements critiques | ✅ | [tests-qualite.md](tests-qualite.md), 205 tests |
| Couverture ≥ 80 % | ✅ | 98,5 % dans SonarQube ([ci-cd.md — Résultats](ci-cd.md#résultats-04122026)) |
| Exécution dans Jenkins + rapport | ✅ | étape Tests du [Jenkinsfile](../Jenkinsfile), rapports JUnit + Cobertura publiés dans Jenkins |
| Analyse SonarQube + Quality Gate bloquant | ✅ | Quality Gate « Urban Mobility » (couverture ≥ 80 %, duplication ≤ 3 %, notes A) ; blocage constaté au build #3, puis vert ([ci-cd.md](ci-cd.md#le-quality-gate-bloque-réellement)) |
| Périmètre exclu expliqué | ✅ | [tests-qualite.md — Périmètre](tests-qualite.md#périmètre-de-couverture) |

## §5.5 – §5.9

| Bloc | État |
|---|---|
| §5.5 Jenkins (checkout → vérification) | ✅ 9 étapes en vert jusqu'au cluster K3s, déclenchement automatique (build #7, [ci-cd.md](ci-cd.md#premier-pipeline-complet-jusquau-cluster)) |
| §5.6 Dockerfiles API/ETL/dashboard | ✅ `docker/`, testés via docker-compose · publiés sur Docker Hub par Jenkins (`naimfer/mobility-*:1.0.0-<commit>`) |
| §5.7 Kubernetes (VM K3s) | ✅ VM Multipass + K3s ; Deployments/Services/probes/ressources, ConfigMap, Secret hors Git, StatefulSets, CronJob ([kubernetes.md](kubernetes.md)) |
| §5.8 Cassandra 3 nœuds RF=3 + 5 scénarios | ✅ StatefulSet 3 nœuds, volume par pod, service headless, keyspace `NetworkTopologyStrategy` RF=3, topologie vérifiée (`nodetool status`, `describecluster`, `getendpoints`), RF vs CL expliqué ; 5 scénarios exécutés et commentés le 04/12/2026 ([cassandra.md](cassandra.md), [journal](preuves/cassandra-scenarios-2026-12-04.log)) |
| §5.9 Prometheus / Grafana | ✅ Prometheus + kube-state-metrics + node-exporter + cAdvisor sur K3s, 10 règles d'alerte, dashboard Grafana provisionné depuis Git (pod indisponible, nœud Cassandra injoignable, ressources), différence métier / technique expliquée ([monitoring.md](monitoring.md)) |

## §6 Exigences transverses

| Exigence | État | Preuve |
|---|---|---|
| Aucun secret dans Git / images | ✅ | `.env` ignoré, `.dockerignore`, mot de passe via variable d'environnement uniquement |
| Résilience : erreurs, health checks, persistance | ✅ | applicatif ; probes startup/readiness/liveness, volumes persistants, `maxUnavailable: 0`, PDB Cassandra ([kubernetes.md](kubernetes.md)) |
| Rollback documenté et testé (§7) | ✅ | automatique (post failure Jenkins) et manuel (job `urban-mobility-rollback`, script VM) ; 8 rollbacks réels : 5 automatiques sur incident (builds #9, #11, #12, #15, #17), 1 automatique sur release défectueuse sans aucune requête en échec, 2 manuels via Jenkins ([rollback.md](rollback.md#tests-réels)) |
| Reproductibilité | ✅ | local : `docker compose up` ; chaîne complète en 5 étapes scriptées ([README — Installation complète](../README.md#installation-complète--de-zéro-au-cluster)) ; manifests, dashboards et configuration CI versionnés |
