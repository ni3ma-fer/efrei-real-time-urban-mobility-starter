# Real-Time Urban Mobility Intelligence

Projet individuel EFREI M2 DE2 — Intégration et déploiement continu.

Supervision de la flotte de vélos électriques Dott à Paris : un pipeline collecte toutes les 5 minutes l'état des ~5 000 véhicules (flux GBFS) et la météo (Open-Meteo). Il stocke l'état courant dans PostgreSQL et l'historique dans Cassandra (3 nœuds, RF=3). Une API FastAPI l'expose à un tableau de bord Streamlit. Jenkins teste, analyse (SonarQube), construit et publie les images sur Docker Hub, puis déploie sur un cluster Kubernetes (K3s).

Dépôt de départ : [Santoudllo/efrei-real-time-urban-mobility-starter](https://github.com/Santoudllo/efrei-real-time-urban-mobility-starter) · branche de travail : `dev`

## Démarrage rapide (développement local)

Prérequis : Docker Desktop, Python 3.12+.

```bash
cp .env.example .env              # puis remplacer POSTGRES_PASSWORD
docker compose up -d --build      # PostgreSQL, Cassandra (1 nœud), API, ETL en boucle, dashboard
```

- Dashboard : http://localhost:8501
- Swagger UI (documentation interactive de l'API) : http://localhost:8000/docs · ReDoc : http://localhost:8000/redoc
- Santé : http://localhost:8000/api/health
- Première collecte : ~1 min après le démarrage de Cassandra (`docker compose logs -f etl`)

Tests :

```bash
python -m venv .venv && .venv/Scripts/activate      # Linux/macOS : source .venv/bin/activate
pip install -r requirements/dev.txt
pytest --cov                                         # échoue sous 80 % de couverture
```

## Organisation

| Dossier | Contenu |
|---|---|
| [`mobility/`](mobility) | code applicatif : règles métier (`domain/`), ETL (`etl/`), stockage (`storage/`), API (`api/`) |
| [`starter/`](starter) | clients Dott et Open-Meteo fournis par le starter kit, réutilisés par l'ETL |
| [`frontend/`](frontend) | dashboard Streamlit |
| [`tests/`](tests) | tests unitaires et API (pytest) |
| [`docker/`](docker) | Dockerfiles (`api`, `etl`, `dashboard`) |
| [`ci/`](ci) | Jenkins et SonarQube (Docker, configuration as code) ; pipeline : [`Jenkinsfile`](Jenkinsfile) |
| [`database/`](database) | schémas PostgreSQL et Cassandra exportés |
| [`k8s/`](k8s) | manifests Kubernetes |
| [`monitoring/`](monitoring) | correspondance indicateurs attendus / dashboard (manifests dans [`k8s/monitoring/`](k8s/monitoring)) |
| [`docs/`](docs) | documentation détaillée |

## Documentation

- [Architecture](docs/architecture.md)
- [Pipeline ETL](docs/data-pipeline.md) : sources, nettoyage, règles métier, stratégie d'alimentation
- [Stockage](docs/stockage.md) : PostgreSQL, Cassandra, modèle de données
- [API](docs/api.md) : endpoints, filtres, erreurs, métriques
- [Dashboard](docs/dashboard.md) : KPI, graphiques, carte, filtres, cas d'usage batterie < 20 %
- [CI/CD](docs/ci-cd.md) : Jenkins, SonarQube, Quality Gate, publication Docker Hub
- [Kubernetes](docs/kubernetes.md) : VM K3s, accès de Jenkins
- [Cassandra : réplication et cohérence](docs/cassandra.md) : RF=3, scénarios ONE/QUORUM/ALL
- [Supervision](docs/monitoring.md) : Prometheus, Grafana, alertes
- [Rollback](docs/rollback.md) : retour à une release précédente, automatique ou manuel, et tests réels
- [Configuration](docs/configuration.md) : variables d'environnement
- [Tests et qualité](docs/tests-qualite.md)
- [Conformité au cahier des charges](docs/conformite.md) : état de chaque exigence

## Sécurité

Aucun secret n'est versionné : `.env` est ignoré par Git et exclu des images (`.dockerignore`). Sur Kubernetes, le mot de passe PostgreSQL est un Secret créé hors du dépôt ; dans Jenkins, les accès Docker Hub, SonarQube et SSH sont des credentials Jenkins.

## Sources de données

- Dott GBFS Paris : https://gbfs.api.ridedott.com/public/v2/paris/gbfs.json (public, sans clé)
- Open-Meteo : https://api.open-meteo.com/v1/forecast — données météo [Open-Meteo.com](https://open-meteo.com/), licence CC BY 4.0
