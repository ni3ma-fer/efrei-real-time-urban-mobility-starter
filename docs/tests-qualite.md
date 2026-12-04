# Tests et qualité

Code : [`tests/`](../tests) · Configuration : [`pytest.ini`](../pytest.ini), [`.coveragerc`](../.coveragerc)

```bash
pip install -r requirements/dev.txt
pytest --cov --cov-report=term --cov-report=xml --junitxml=reports/junit.xml
```

Produit `reports/coverage.xml` (lu par SonarQube) et `reports/junit.xml` (lu par Jenkins). La commande échoue si la couverture passe sous 80 % (`fail_under = 80`).

## Ce qui est testé

Aucun test n'appelle Internet ni une vraie base : les API sources sont simulées, PostgreSQL est remplacé par SQLite en mémoire (mêmes requêtes SQLAlchemy), Cassandra par une session factice qui enregistre le CQL.

| Fichier | Périmètre |
|---|---|
| `unit/test_rules.py` | seuils 20 %/40 % (bornes incluses), disponibilité, statut, conversions %, km, emprise Paris |
| `unit/test_kpis.py` | 7 KPI, moyennes avec valeurs nulles, histogrammes (dernière tranche fermée), statuts |
| `unit/test_transform.py` | chaque règle de nettoyage : identifiant, doublons, coordonnées, batterie/autonomie invalides, dates futures/aberrantes, booléens hétérogènes, météo (fuseau, bornes) |
| `unit/test_extract.py` | reprises avec attente croissante, erreurs non réessayées, flux invalide, sources optionnelles |
| `unit/test_pipeline.py` | exécution complète, Cassandra en panne → `partial`, extraction en échec → `failed` sans perte de l'état courant |
| `unit/test_postgres_repository.py` | filtres combinés, pagination, rechargement atomique, upserts, historique borné, journal |
| `unit/test_cassandra_store.py` | CQL du keyspace (RF, stratégie), clés de partition/clustering, TTL, niveau de cohérence appliqué, échecs d'écriture, lecture par jour |
| `unit/test_config.py` | variables d'environnement, valeurs invalides, mot de passe absent du `repr` |
| `unit/test_starter_clients_errors.py` | clients du starter kit : erreur réseau, JSON invalide, flux absent |
| `api/test_health_and_metrics.py` | liveness/readiness, 503 si PostgreSQL tombe, `degraded` si Cassandra tombe, métriques Prometheus |
| `api/test_vehicles_and_stats.py` | chaque endpoint, filtres, erreurs 404/422/503, historique PostgreSQL et Cassandra |
| `api/test_cassandra_provider.py` | reconnexion Cassandra limitée à une tentative toutes les 30 s |
| `frontend/test_api_client.py` | client du dashboard : pagination, erreurs HTTP et réseau, 404 tolérés, health en 503 |
| `frontend/test_ui.py` | fragments HTML : 7 KPI, barre de santé, bandeau, fiche véhicule, échappement des valeurs de l'API |
| `frontend/test_helpers_and_charts.py` | filtres → paramètres d'API, périodes, formats français, couleurs et encodage secondaire des véhicules critiques, graphiques vides |

État au 04/12/2026 : **205 tests, couverture 98 %** (lignes + branches) ; `frontend/api_client.py`, `helpers.py`, `charts.py` et `ui.py` à 100 %.

## Périmètre de couverture

Inclus : `mobility/` (ETL, règles métier, stockage, API), `starter/api/` (clients utilisés par l'ETL), `frontend/` (client API, fonctions d'aide et graphiques du dashboard).

Exclus, avec justification :

| Fichier | Raison |
|---|---|
| `starter/main.py` | script de démonstration du starter kit : affichage console, aucune logique utilisée en production |
| `scripts/`, `ci/` | outillage hors application : export des schémas et de la spécification OpenAPI, installation de Jenkins/SonarQube ; vérifiés en les exécutant |
| `frontend/app.py` | mise en page Streamlit (appels `st.*`) ; la logique testable (appels API, couleurs, préparation des données) est extraite dans des modules couverts |
| lignes `# pragma: no cover` | connexion à un vrai cluster Cassandra et points d'entrée `main()` : vérifiés par l'exécution réelle (docker-compose, Kubernetes) |

Le même périmètre est déclaré à SonarQube (`sonar.coverage.exclusions`) pour que le pourcentage affiché dans SonarQube soit celui mesuré ici.
