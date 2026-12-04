# Data Pipeline

Le pipeline est dans le package [`mobility/etl/`](../mobility/etl) et réutilise les clients de [`starter/api/`](../starter/api).

```bash
python -m mobility.etl --once   # une collecte
python -m mobility.etl --loop   # collecte toutes les ETL_INTERVAL_SECONDS
```

Documentation : [docs/data-pipeline.md](../docs/data-pipeline.md) (sources, nettoyage, règles métier, stratégie d'alimentation PostgreSQL + Cassandra).
