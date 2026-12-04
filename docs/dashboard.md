# Dashboard Streamlit

Code : [`frontend/`](../frontend) · Image : [`docker/dashboard.Dockerfile`](../docker/dashboard.Dockerfile) · Configuration : [`.streamlit/config.toml`](../.streamlit/config.toml)

Le dashboard ne lit aucune base : toutes les données passent par l'API FastAPI (`API_URL`, `http://api:8000` dans Docker). Il affiche donc exactement ce que le pipeline a chargé dans PostgreSQL et Cassandra.

## Lancer

```bash
docker compose up -d --build        # http://localhost:8501
```

Hors Docker, avec l'API démarrée sur le port 8000 :

```bash
pip install -r requirements/dashboard.txt
streamlit run frontend/app.py
```

## Organisation du code

| Fichier | Rôle | Testé |
|---|---|---|
| `api_client.py` | appels HTTP, pagination de `/api/vehicles`, messages d'erreur lisibles, 404 tolérés | 100 % |
| `helpers.py` | filtres → paramètres d'API, couleurs, mise en forme française, données de la carte | 100 % |
| `charts.py` | graphiques Plotly | 100 % |
| `ui.py` | feuille de style et fragments HTML (bandeau, cartes KPI, barre de santé, fiche véhicule) | 100 % |
| `app.py` | mise en page Streamlit uniquement | exclu (voir [tests-qualite.md](tests-qualite.md#périmètre-de-couverture)) |

La logique est sortie de `app.py` pour pouvoir la tester sans lancer Streamlit.

## Couverture du cahier des charges (§5.3)

### 7 KPI

| KPI | Source |
|---|---|
| Véhicules | `total_vehicles` |
| Disponibles | `available_vehicles` : estimation « ni désactivé, ni réservé » (règle GBFS, rappelée dans l'infobulle) |
| Batterie moyenne | `avg_battery_pct` |
| Critiques (< 20 %) | `critical_vehicles` + part de la flotte |
| Désactivés | `disabled_vehicles` |
| Réservés | `reserved_vehicles` |
| Autonomie moyenne | `avg_range_km` |

Tous viennent de `GET /api/kpis` et suivent les filtres de la barre latérale.

### Graphiques (onglet « Analyses »)

Le cahier des charges en demande 5 ; le dashboard en propose 7.

| Graphique | Endpoint |
|---|---|
| Répartition des niveaux de batterie (critique / faible / correct) | `/api/stats/battery` |
| Répartition des statuts (disponible / réservé / désactivé) | `/api/stats/status` |
| Distribution des charges par tranche de 10 % | `/api/stats/battery` |
| Distribution des autonomies par tranche de 10 km | `/api/stats/range` |
| Évolution de la batterie moyenne | `/api/history/fleet` |
| Évolution du nombre de véhicules critiques | `/api/history/fleet` |
| Température à Paris | `/api/history/fleet` (météo jointe à chaque snapshot) |

Les trois courbes suivent la période choisie (dernière heure, 6 h, 24 h, 7 jours ou dates personnalisées).

### Carte

- Folium (fond OpenStreetMap), un point par véhicule, rendu canvas pour tenir ~5 000 points.
- Couleur selon la batterie : rouge < 20 %, orange 20–40 %, vert ≥ 40 %, gris si inconnue.
- Les véhicules critiques ont aussi un point plus gros cerclé de noir : la distinction ne repose pas que sur la couleur (rouge et vert sont confondus par les daltoniens).
- Survol : identifiant et batterie. Clic : fiche du véhicule sous la carte (batterie, autonomie, statut, type, position, dernière remontée) et courbe de charge sur ses derniers snapshots, lue dans Cassandra via `GET /api/vehicles/{bike_id}`.

### Filtres (barre latérale)

| Filtre | Paramètre d'API |
|---|---|
| Uniquement batterie < 20 % | `battery_level=critical` |
| Batterie (%) | `min_battery`, `max_battery` |
| Autonomie (km) | `min_range_km`, `max_range_km` |
| Disponibilité | `available=true/false` |
| Type de véhicule | `vehicle_type` (liste lue dans `/api/vehicle-types`) |
| Période | `start`, `end` de `/api/history/fleet` |

Les filtres s'appliquent aux KPI, à la carte, aux répartitions et au tableau. Un filtre laissé à sa valeur par défaut n'envoie aucun paramètre.

### Actualisation et fraîcheur

- Automatique toutes les 1 ou 5 minutes, ou désactivée ; bouton « Actualiser maintenant » qui vide le cache.
- Seule la zone de données est rechargée (`st.fragment(run_every=…)`) : les filtres ne sont pas réinitialisés.
- Les réponses de l'API sont mises en cache 30 s.
- En-tête : date de la dernière ingestion (heure de Paris), son âge et un indicateur : vert si elle a moins de deux cycles de retard (≤ 11 min), orange jusqu'à 1 h, rouge au-delà, avec un avertissement dès qu'elle n'est plus verte. Il affiche aussi l'état de PostgreSQL et de Cassandra et la météo courante.

### Cas d'usage « véhicules sous 20 % »

Onglet « Véhicules critiques » : liste triée par batterie croissante, avec position, autonomie et dernière remontée, et export CSV (séparateur `;`, UTF-8 avec BOM pour Excel). L'interrupteur « Uniquement batterie < 20 % » restreint en plus toute la page (KPI, carte, graphiques) à ces véhicules : c'est la vue de l'équipe qui organise le rechargement.

L'onglet « Qualité des données » liste les dernières ingestions (statut, durée, lignes chargées, lignes rejetées).

## Mise en page

De haut en bas :

1. **Bandeau** bleu : titre, puis des pastilles d'état. Elles donnent la fraîcheur de la dernière ingestion (date et âge), l'état de l'API, de PostgreSQL et de Cassandra, et la météo courante (température, humidité, précipitations, vent).
2. **7 cartes KPI** : une icône, une couleur d'accent par indicateur et une ligne de contexte (part de la flotte pour les effectifs). Une infobulle donne la définition des KPI « Disponibles » et « Critiques ».
3. **Santé des batteries** : barre segmentée critique / faible / correct avec effectifs et pourcentages. C'est la vue de l'état de la flotte en un coup d'œil.
4. **Onglets** en pilules : Carte, Analyses, Véhicules critiques, Qualité des données.
5. Chaque graphique, la carte, la fiche véhicule et les tableaux sont dans des cartes blanches à coins arrondis sur fond gris clair.

La fiche véhicule affiche un badge de niveau, la charge en grand avec une jauge colorée, puis les caractéristiques et la courbe de charge.

La feuille de style est dans `frontend/ui.py` (constante `CSS`), injectée une fois au démarrage. Les cartes Streamlit sont ciblées par leur clé (`st.container(key="card-…")` → classe `st-key-card-…`), et les onglets par `role="tab"` : ces sélecteurs ne dépendent pas des classes générées par Streamlit, qui changent d'une version à l'autre.

## Couleurs et lisibilité

| Usage | Couleurs |
|---|---|
| Niveaux de batterie | critique `#dc3c3d`, faible `#f18a59`, correct `#0aac23`, inconnue `#8a8a8a` |
| Statuts | disponible `#257de0`, réservé `#f2a600`, désactivé `#e24d8b` |
| Série unique | `#257de0` (batterie moyenne, autonomie) ; `#6a4ce2` (température) |

- Les palettes ont été vérifiées avec un outil de contrôle des couleurs (luminance, contraste, simulation de daltonisme). La palette des statuts passe ; le couple rouge/vert des niveaux, imposé par le cahier des charges, échoue en daltonisme. Il est compensé par des libellés sur chaque barre et par la forme des points critiques sur la carte.
- Les barres affichent le nombre et le pourcentage, car l'orange et le jaune ont moins de 3:1 de contraste sur fond blanc.
- La température a son propre graphique : pas de double axe Y avec la batterie.
- Les nombres sont au format français (`5 035`, `53,5 %`) ; les dates sont en heure de Paris.

## Différence avec Grafana

Le dashboard Streamlit sert l'exploitation métier : où sont les véhicules à recharger, quel est l'état de la flotte. Grafana (§5.9) sert la supervision technique : santé des pods, latence et erreurs de l'API, durée des ingestions, métriques Prometheus.

## Erreurs

Si l'API est injoignable, la page affiche « Impossible de joindre l'API » et s'arrête là. Si un endpoint renvoie une erreur, le message (code HTTP et `detail`) remplace la zone de données ; la barre latérale reste utilisable. Si Cassandra est indisponible, la fiche véhicule s'affiche sans historique.
