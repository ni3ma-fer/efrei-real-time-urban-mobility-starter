# Stockage : PostgreSQL et Cassandra

Code : [`mobility/storage/postgres.py`](../mobility/storage/postgres.py), [`mobility/storage/cassandra.py`](../mobility/storage/cassandra.py)
Schémas exportés : [`database/postgres/schema.sql`](../database/postgres/schema.sql), [`database/cassandra/schema.cql`](../database/cassandra/schema.cql) (régénérer avec `python scripts/export_schemas.py`).

## Rôle de chaque base

| | PostgreSQL | Cassandra |
|---|---|---|
| Contenu | état courant de la flotte, référentiel des types, agrégats par snapshot, météo, journal des ingestions | historique de **chaque véhicule à chaque collecte** + agrégats par jour |
| Volume | ~5 000 lignes courantes + 1 ligne d'agrégat par collecte | ~1,4 M lignes/jour (TTL 7 jours) |
| Requêtes | filtres combinés (batterie, autonomie, statut, type), comptages, tri | lecture par clé : un véhicule, ou un jour |
| Pourquoi ce choix | requêtes ad hoc du dashboard, transactions (rechargement atomique de l'état courant) | écritures massives en série temporelle, réplication sur 3 nœuds, tolérance de panne |
| Lu par | tous les endpoints de l'API | `GET /api/vehicles/{id}` (historique), `GET /api/history/fleet?source=cassandra` |

## PostgreSQL

| Table | Clé | Alimentation |
|---|---|---|
| `vehicles_current` | `bike_id` | vidée et rechargée à chaque snapshot (une transaction) |
| `vehicle_types` | `vehicle_type_id` | upsert |
| `fleet_snapshots` | `snapshot_ts` | 1 ligne par collecte : KPI + météo du moment |
| `weather_observations` | `observed_at` | upsert |
| `ingestion_runs` | `id` (séquence) | 1 ligne par exécution ETL : statut, durée, compteurs de qualité, erreur |

Index sur `vehicles_current` : `battery_pct`, `battery_level`, `is_available`, `vehicle_type_id` (colonnes filtrées par le dashboard).

Le schéma est créé au démarrage de l'API et de l'ETL (`metadata.create_all`, idempotent). Les mêmes requêtes SQLAlchemy tournent sur SQLite en mémoire dans les tests ; seul l'upsert (`INSERT … ON CONFLICT`) passe par le dialecte de la base.

## Cassandra

Keyspace :

```sql
CREATE KEYSPACE IF NOT EXISTS mobility
  WITH replication = {'class': 'NetworkTopologyStrategy', 'datacenter1': 3};
```

`NetworkTopologyStrategy` plutôt que `SimpleStrategy` : elle place les réplicas en tenant compte des racks et datacenters déclarés par le snitch (`GossipingPropertyFileSnitch`), c'est la stratégie recommandée hors tests jetables. Le RF vient de `CASSANDRA_REPLICATION_FACTOR` : 3 sur Kubernetes, 1 dans docker-compose (un seul nœud).

### `vehicle_snapshots_by_vehicle`

```
PRIMARY KEY ((bike_id), snapshot_ts)   CLUSTERING ORDER BY (snapshot_ts DESC)
```

- **Clé de partition `bike_id`** : toutes les mesures d'un véhicule sont sur les mêmes réplicas ; la requête « historique de ce véhicule » lit une seule partition.
- **Clé de clustering `snapshot_ts DESC`** : lignes triées du plus récent au plus ancien ; `LIMIT n` renvoie les n derniers snapshots sans tri.
- Taille d'une partition : 288 lignes/jour × 7 jours (TTL) ≈ 2 000 lignes, très en dessous des limites recommandées.

### `fleet_snapshots_by_day`

```
PRIMARY KEY ((day), snapshot_ts)   CLUSTERING ORDER BY (snapshot_ts DESC)
```

- Partition par **jour UTC** (bucketing temporel) : une partition par jour borne la taille (288 lignes) et évite une partition unique qui grossirait indéfiniment.
- Une période est lue jour par jour, avec un filtre de plage sur `snapshot_ts`.

### Niveaux de cohérence utilisés par l'application

| Opération | Niveau | Raison |
|---|---|---|
| Écriture ETL | `LOCAL_QUORUM` (2 réplicas sur 3) | une écriture acquittée survit à la perte d'un nœud |
| Lecture API | `LOCAL_ONE` | historique affiché à titre indicatif ; disponibilité privilégiée |

Ces valeurs sont configurables (`CASSANDRA_WRITE_CONSISTENCY`, `CASSANDRA_READ_CONSISTENCY`). Les tests de réplication RF=3 et les scénarios ONE/QUORUM/ALL sont dans [cassandra.md](cassandra.md).

### Tolérance de panne côté application

- ETL : si Cassandra est injoignable, l'exécution passe en `partial` ; PostgreSQL est à jour.
- API : la connexion Cassandra est ouverte à la première requête qui en a besoin, et retentée au plus toutes les 30 s en cas d'échec. Pendant une panne, `/api/health` renvoie `degraded` (HTTP 200), les endpoints PostgreSQL fonctionnent, la fiche véhicule indique `history_available: false`.
