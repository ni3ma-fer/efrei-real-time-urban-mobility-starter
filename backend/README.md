# Backend – FastAPI

Le code de l'API est dans le package [`mobility/api/`](../mobility/api) (partagé avec l'ETL pour les règles métier et l'accès aux données).

```bash
uvicorn mobility.api.main:app --host 0.0.0.0 --port 8000
```

Documentation : [docs/api.md](../docs/api.md) · Swagger : `/docs` · Health check : `/api/health`
