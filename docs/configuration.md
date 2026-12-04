# Variables d'environnement

Lues par [`mobility/config.py`](../mobility/config.py). En local : fichier `.env` créé à partir de [`.env.example`](../.env.example) (ignoré par Git). Sur Kubernetes : ConfigMap pour les valeurs non sensibles, Secret pour le mot de passe.

| Variable | Défaut | Composant | Sensible | Description |
|---|---|---|---|---|
| `APP_ENV` | `development` | API, ETL | non | nom de l'environnement |
| `LOG_LEVEL` | `INFO` | API, ETL | non | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `WEATHER_LATITUDE` / `WEATHER_LONGITUDE` | `48.8566` / `2.3522` | ETL | non | point de mesure météo (Paris) |
| `HTTP_TIMEOUT_SECONDS` | `20` | ETL | non | timeout des appels Dott / Open-Meteo |
| `HTTP_MAX_RETRIES` | `3` | ETL | non | tentatives par appel |
| `HTTP_BACKOFF_SECONDS` | `2` | ETL | non | attente × n° de tentative |
| `ETL_INTERVAL_SECONDS` | `300` | ETL (`--loop`) | non | période de collecte |
| `POSTGRES_HOST` / `POSTGRES_PORT` | `localhost` / `5432` | API, ETL | non | |
| `POSTGRES_DB` / `POSTGRES_USER` | `mobility` / `mobility` | API, ETL | non | |
| `POSTGRES_PASSWORD` | *(vide)* | API, ETL, PostgreSQL | **oui** | jamais versionné ; Secret Kubernetes `mobility-secrets` |
| `DATABASE_URL` | *(non défini)* | API, ETL | oui | remplace l'URL construite (ex. `sqlite:///...` pour un essai sans PostgreSQL) |
| `CASSANDRA_ENABLED` | `true` | API, ETL | non | `false` = pas d'historique Cassandra |
| `CASSANDRA_HOSTS` | `localhost` | API, ETL | non | points de contact séparés par des virgules |
| `CASSANDRA_PORT` | `9042` | API, ETL | non | |
| `CASSANDRA_KEYSPACE` | `mobility` | API, ETL | non | |
| `CASSANDRA_DATACENTER` | `datacenter1` | API, ETL | non | DC local (doit correspondre à `CASSANDRA_DC` des nœuds) |
| `CASSANDRA_REPLICATION_FACTOR` | `3` | ETL | non | RF du keyspace à sa création (1 en docker-compose) |
| `CASSANDRA_WRITE_CONSISTENCY` | `LOCAL_QUORUM` | ETL | non | niveau de cohérence des écritures |
| `CASSANDRA_READ_CONSISTENCY` | `LOCAL_ONE` | API | non | niveau de cohérence des lectures |
| `CASSANDRA_SNAPSHOT_TTL_SECONDS` | `604800` (7 j) | ETL | non | durée de conservation de l'historique |

Une valeur numérique invalide (ex. `POSTGRES_PORT=abc`) arrête le démarrage avec un message qui nomme la variable. Le mot de passe n'apparaît pas dans `repr(Settings)` ni dans les logs.
