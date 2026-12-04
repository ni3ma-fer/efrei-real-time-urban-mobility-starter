# Tests

```bash
pip install -r requirements/dev.txt
pytest --cov --cov-report=xml --junitxml=reports/junit.xml
```

| Dossier | Contenu |
|---|---|
| `unit/` | règles métier, KPI, extract/transform, pipeline, dépôts PostgreSQL et Cassandra, configuration |
| `api/` | endpoints FastAPI, health checks, métriques, comportement en cas de panne des bases |
| `frontend/` | client API et fonctions d'aide du dashboard |
| `conftest.py`, `factories.py` | fixtures (SQLite en mémoire, fausse session Cassandra) et données de test |

Seuils : couverture ≥ 80 % (`.coveragerc`), duplication < 3 % (Quality Gate SonarQube).
Détail et périmètre exclu : [docs/tests-qualite.md](../docs/tests-qualite.md).
