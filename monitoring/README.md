# Monitoring

La supervision est déployée sur le cluster K3s avec l'application. Ses manifests sont dans [`k8s/monitoring/`](../k8s/monitoring) et sa documentation dans [`docs/monitoring.md`](../docs/monitoring.md).

| Indicateur attendu par le starter kit | Panneau Grafana / alerte |
|---|---|
| disponibilité et santé du backend | « API : pods disponibles », « PostgreSQL », « Nœuds Cassandra vus par l'API » ; alertes `ApiIndisponible`, `PostgresInjoignable` |
| nombre de requêtes HTTP | « Requêtes par seconde » (par code HTTP) |
| latence des requêtes | « Latence p50 / p95 » |
| taux d'erreurs | « Taux d'erreurs 5xx » |
| état du pipeline et date de dernière ingestion | « Dernière collecte », « Âge du dernier snapshot » ; alerte `IngestionEnRetard` |
| état des services déployés | « Pods non prêts », « Pods prêts par composant », « Nœuds Cassandra prêts », redémarrages ; alertes `PodNonPret`, `CassandraNoeudInjoignable` |

Le dashboard métier (Streamlit, port 30501) et la supervision technique (Grafana, port 30300) sont deux outils distincts : voir [docs/monitoring.md](../docs/monitoring.md#dashboard-métier-et-supervision-technique).
