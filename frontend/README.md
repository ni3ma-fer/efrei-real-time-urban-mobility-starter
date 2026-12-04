# Dashboard

Dashboard Streamlit (option A du starter kit). Il consomme uniquement l'API FastAPI.

| Fichier | Rôle |
|---|---|
| `app.py` | page Streamlit : barre latérale, en-tête, KPI, onglets |
| `api_client.py` | client HTTP de l'API (`API_URL`, défaut `http://localhost:8000`) |
| `helpers.py` | filtres, couleurs, mise en forme, données de la carte |
| `charts.py` | graphiques Plotly |
| `ui.py` | style (CSS) et composants HTML : bandeau, cartes KPI, fiche véhicule |

Lancer avec l'API démarrée :

```bash
pip install -r frontend/requirements-python.txt
streamlit run frontend/app.py          # http://localhost:8501
```

Avec Docker : `docker compose up -d --build dashboard`.

Fonctionnalités, couleurs et correspondance avec le cahier des charges : [docs/dashboard.md](../docs/dashboard.md).
