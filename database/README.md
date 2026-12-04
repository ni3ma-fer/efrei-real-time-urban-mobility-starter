# Stockage des données

| Fichier | Contenu |
|---|---|
| [`postgres/schema.sql`](postgres/schema.sql) | tables PostgreSQL (état courant, référentiel, agrégats, météo, journal des ingestions) |
| [`cassandra/schema.cql`](cassandra/schema.cql) | keyspace RF=3 et tables d'historique Cassandra |

Ces fichiers sont générés depuis le code (`mobility/storage/`) par `python scripts/export_schemas.py`. Les tables sont créées automatiquement au démarrage de l'API et de l'ETL.

Rôle de chaque base, clés de partition/clustering et alimentation : [docs/stockage.md](../docs/stockage.md).
