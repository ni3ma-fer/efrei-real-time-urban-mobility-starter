# Architecture

## Vue d'ensemble

```mermaid
flowchart LR
    subgraph Sources
        DOTT[Dott GBFS Paris]
        METEO[Open-Meteo]
    end

    subgraph K3S["VM Ubuntu (Multipass) — cluster K3s"]
        ETL["CronJob etl<br/>toutes les 5 min"]
        PG[("PostgreSQL<br/>StatefulSet")]
        CASS[("Cassandra x3<br/>StatefulSet, RF=3")]
        API["API FastAPI<br/>Deployment"]
        DASH["Dashboard Streamlit<br/>Deployment"]
        PROM[Prometheus]
        GRAF[Grafana]
    end

    subgraph CI["Poste Windows — Docker"]
        JENKINS[Jenkins]
        SONAR[SonarQube]
    end

    GH[GitHub<br/>fork, branche dev] -->|poll SCM| JENKINS
    JENKINS -->|analyse + Quality Gate| SONAR
    JENKINS -->|push images| HUB[Docker Hub<br/>naimfer/mobility-*]
    JENKINS -->|SSH : kubectl apply / set image| K3S
    HUB -->|pull| K3S

    DOTT --> ETL
    METEO --> ETL
    ETL -->|état courant, agrégats| PG
    ETL -->|historique| CASS
    API --> PG
    API --> CASS
    DASH -->|HTTP| API
    PROM -->|scrape /metrics| API
    GRAF --> PROM
```

## Composants

| Composant | Technologie | Image | Rôle |
|---|---|---|---|
| ETL | Python 3.12, Pandas | `naimfer/mobility-etl` | collecte, nettoyage, chargement des deux bases ([data-pipeline.md](data-pipeline.md)) |
| API | FastAPI, SQLAlchemy, cassandra-driver | `naimfer/mobility-api` | seule porte d'accès aux données pour le dashboard ([api.md](api.md)) |
| Dashboard | Streamlit, Plotly, Folium | `naimfer/mobility-dashboard` | tableau de bord métier ; n'accède jamais aux bases directement |
| PostgreSQL 16 | | image officielle | état courant, agrégats ([stockage.md](stockage.md)) |
| Cassandra 4.1 | 3 nœuds | image officielle | historique répliqué RF=3 |
| Prometheus + Grafana | | images officielles | supervision technique, distincte du dashboard métier |
| Jenkins + SonarQube | | conteneurs sur le poste | chaîne CI/CD |

## Environnement de déploiement

Le cahier des charges demande un cluster Kubernetes sur VPS ou cloud. **Avec l'accord du formateur**, la cible est une **machine virtuelle Ubuntu 24.04 créée avec Multipass** (Hyper-V) sur le poste de développement, qui joue le rôle du serveur distant :

- accès uniquement par SSH et par l'API Kubernetes, comme un VPS ;
- cluster **K3s** (distribution Kubernetes légère citée par le cahier des charges) ;
- Jenkins, qui tourne hors de la VM, déploie par SSH.

Ressources de la VM : 4 vCPU, 12 Go de RAM, 40 Go de disque (Cassandra limité à 512 Mo de heap par nœud).

## Organisation du dépôt

```
mobility/            code applicatif (package Python unique, périmètre Sonar)
  domain/            règles métier et KPI (fonctions pures)
  etl/               extract / transform / pipeline ; python -m mobility.etl
  storage/           PostgreSQL (SQLAlchemy Core) et Cassandra
  api/               FastAPI : routers/, schemas, métriques Prometheus
starter/             clients Dott et Open-Meteo fournis par le starter kit (réutilisés par l'ETL)
frontend/            dashboard Streamlit
tests/               unit/, api/, frontend/
requirements/        dépendances par image (base, api, etl, dashboard, dev)
docker/              Dockerfiles
database/            schémas exportés (SQL, CQL)
k8s/                 manifests Kubernetes
monitoring/          configuration Prometheus / Grafana
docs/                documentation
scripts/             utilitaires (export des schémas, etc.)
docker-compose.yml   environnement de développement local
```

Un seul package Python pour l'API et l'ETL : les règles métier et l'accès aux données sont écrits une fois et testés une fois ; chaque image n'installe que ses dépendances (`requirements/<composant>.txt`).
