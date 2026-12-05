# Documentation

| Document | Contenu |
|---|---|
| [architecture.md](architecture.md) | schéma d'ensemble, composants, environnement de déploiement, organisation du dépôt |
| [data-pipeline.md](data-pipeline.md) | sources et structure réelle, gestion des erreurs, règles de nettoyage, règles métier, stratégie d'alimentation |
| [stockage.md](stockage.md) | rôle de PostgreSQL et de Cassandra, schémas, clés de partition/clustering, cohérence |
| [api.md](api.md) | Swagger / OpenAPI, endpoints, filtres, codes d'erreur, métriques Prometheus |
| [openapi.json](openapi.json) | spécification OpenAPI 3.1 exportée |
| [dashboard.md](dashboard.md) | dashboard Streamlit : KPI, graphiques, carte, filtres, actualisation, couleurs |
| [ci-cd.md](ci-cd.md) | Jenkins, SonarQube, Quality Gate, étapes du pipeline, tags Docker, credentials |
| [kubernetes.md](kubernetes.md) | VM K3s, manifests, déploiement et vérification |
| [cassandra.md](cassandra.md) | Cassandra sur K3s : topologie, RF=3, RF vs niveau de cohérence, 5 scénarios ONE/QUORUM/ALL exécutés |
| [monitoring.md](monitoring.md) | Prometheus, Grafana, alertes, dashboard métier vs supervision technique |
| [rollback.md](rollback.md) | rollback automatique, manuel (Jenkins, VM), `kubectl rollout undo`, tests réels |
| [configuration.md](configuration.md) | variables d'environnement |
| [tests-qualite.md](tests-qualite.md) | tests, couverture, périmètre exclu |
| [conformite.md](conformite.md) | suivi de chaque exigence du cahier des charges |
| [rapport-captures.pdf](rapport-captures.pdf) | rapport PDF : la plateforme en captures commentées (dashboard, API, Jenkins, SonarQube, Docker Hub, K3s, Cassandra, Grafana), relevés du 04/12/2026 |
| [video/demo-urban-mobility.mp4](video/demo-urban-mobility.mp4) | vidéo de démonstration (5 min, 1080p) : pipeline déclenché par un `git push`, outils de la chaîne, puis captures complémentaires (architecture, Cassandra, rollbacks) |

`architecture.png` est le schéma conceptuel fourni avec le starter kit ; l'architecture réellement implémentée est dans [architecture.md](architecture.md).
