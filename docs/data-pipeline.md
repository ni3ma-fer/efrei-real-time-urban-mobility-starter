# Pipeline ETL

Code : [`mobility/etl/`](../mobility/etl) · Règles métier : [`mobility/domain/rules.py`](../mobility/domain/rules.py) · Tests : [`tests/unit/test_transform.py`](../tests/unit/test_transform.py), [`test_extract.py`](../tests/unit/test_extract.py), [`test_pipeline.py`](../tests/unit/test_pipeline.py)

```
Dott GBFS ─┐                                   ┌─> PostgreSQL : état courant, agrégats, météo, journal
           ├─> extract ─> transform (Pandas) ──┤
Open-Meteo ┘                                   └─> Cassandra  : historique par véhicule + agrégats par jour
```

Lancement :

```bash
python -m mobility.etl --once   # une collecte (CronJob Kubernetes) ; code retour 1 si échec
python -m mobility.etl --loop   # collecte toutes les ETL_INTERVAL_SECONDS (docker-compose)
```

## 1. Sources et structure réelle observée

Relevé du 04/12/2026 sur `https://gbfs.api.ridedott.com/public/v2/paris/gbfs.json` :

| Flux | Utilisation | Constat |
|---|---|---|
| `free_bike_status` | véhicules géolocalisés (source principale) | ~5 000 véhicules, `ttl` = 300 s, tous `dott_bicycle` |
| `vehicle_types` | référentiel du filtre « type de véhicule » | 1 type : `bicycle`, `electric_assist`, `max_range_meters` = 100 000 |
| `station_information` / `station_status` | non utilisés | points virtuels Dott, pas des stations physiques (cf. README du starter kit) |

Champs d'un véhicule : `bike_id`, `vehicle_type_id`, `lat`, `lon`, `current_fuel_percent` (fraction 0–1, observé de 0,09 à 1), `current_range_meters`, `is_disabled`, `is_reserved`, `last_reported` (epoch secondes), `pricing_plan_id`, `rental_uris`.

Au moment du relevé, **aucun véhicule n'était désactivé ni réservé** : les KPI correspondants valent 0. C'est une propriété du flux public (Dott retire probablement ces véhicules du flux), pas un défaut du pipeline ; les tests couvrent les deux cas.

Open-Meteo (`/v1/forecast`, paramètre `current=temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m`, `timezone=Europe/Paris`) renvoie l'heure **locale** sans fuseau (`"2026-12-04T10:15"`) : elle est convertie en UTC.

## 2. Extract — gestion des erreurs

[`extract.py`](../mobility/etl/extract.py) réutilise les clients du starter kit (`starter/api/`) et ajoute :

| Situation | Comportement |
|---|---|
| Erreur réseau, HTTP ≠ 2xx, JSON invalide | 3 tentatives (`HTTP_MAX_RETRIES`), attente 2 s puis 4 s (`HTTP_BACKOFF_SECONDS` × n° de tentative) |
| `free_bike_status` toujours KO, ou `data.bikes` absent | `ExtractionError` → exécution `failed`, l'état courant précédent reste servi |
| `vehicle_types` KO | ignoré (liste vide), avertissement dans les logs |
| Open-Meteo KO | snapshot enregistré sans météo (`temperature_c` = NULL) |

## 3. Transform — règles de nettoyage

[`transform.py`](../mobility/etl/transform.py), appliquées dans cet ordre :

| # | Règle | Ligne rejetée ? | Compteur du rapport |
|---|---|---|---|
| 1 | `bike_id` absent ou vide | oui | `missing_id` |
| 2 | `last_reported` → datetime UTC ; absent, ≤ 0, non numérique ou > maintenant + 1 h → NULL | non | `invalid_last_reported` |
| 3 | doublons de `bike_id` : on garde la remontée la plus récente | oui (les autres) | `duplicates` |
| 4 | `lat`/`lon` absents ou hors emprise Paris (lat 48,70–49,05 ; lon 2,10–2,65) | oui | `invalid_coordinates` |
| 5 | batterie : fraction 0–1 → ×100 ; valeur déjà entre 1 et 100 conservée ; sinon NULL | non | `invalid_battery` |
| 6 | autonomie : mètres → km (÷1000, 2 décimales) ; négative ou non numérique → NULL | non | `invalid_range` |
| 7 | booléens `is_disabled`/`is_reserved` acceptés en bool, 0/1 ou `"true"` ; absents → `false` | non | — |
| 8 | `vehicle_type_id` absent → `unknown` | non | — |

Une batterie ou une autonomie invalide ne supprime pas le véhicule : sa position reste utile sur la carte. Le niveau de batterie passe alors à `unknown`.

Météo : bornes physiques (température −50/60 °C, humidité 0–100 %, précipitations 0–500 mm, vent 0–400 km/h) ; hors bornes → NULL.

Le rapport de qualité est enregistré à chaque exécution dans `ingestion_runs` et consultable via `GET /api/ingestions`.

## 4. Règles métier

| Règle | Définition | Code |
|---|---|---|
| Niveau de batterie | `critical` < 20 % ≤ `low` < 40 % ≤ `ok` ; `unknown` si absente | `battery_level()` |
| Disponible | `not is_disabled and not is_reserved` | `is_available()` |
| Statut | `disabled` si désactivé (prioritaire), sinon `reserved`, sinon `available` | `vehicle_status()` |

**Limite de la règle « disponible »** : elle déduit la disponibilité des deux seuls indicateurs GBFS. Elle ne garantit pas qu'un véhicule est louable (batterie trop faible pour une location, zone interdite, panne non signalée). Le dashboard l'affiche comme « disponible (estimé) ».

## 5. Load — stratégie d'alimentation

Les deux bases sont alimentées par le pipeline à partir du **même snapshot** ; il n'y a pas de réplication PostgreSQL → Cassandra.

1. Ouverture d'une ligne `ingestion_runs` (`running`).
2. PostgreSQL, en transactions :
   - upsert `vehicle_types` et `weather_observations` ;
   - `vehicles_current` est **vidé puis rechargé** dans une seule transaction : un véhicule absent du flux (loué, retiré) sort de l'état courant, et le dashboard ne voit jamais un état à moitié chargé ;
   - insertion de l'agrégat du snapshot dans `fleet_snapshots` (courbes d'évolution).
3. Cassandra : une ligne par véhicule dans `vehicle_snapshots_by_vehicle` + l'agrégat dans `fleet_snapshots_by_day`, cohérence `LOCAL_QUORUM`, TTL 7 jours.
4. Fermeture de la ligne `ingestion_runs` avec statut et compteurs.

| Statut | Signification |
|---|---|
| `success` | PostgreSQL et Cassandra écrits |
| `partial` | PostgreSQL écrit, Cassandra en échec (le dashboard reste à jour, l'historique a un trou) |
| `failed` | extraction ou PostgreSQL en échec ; l'état courant précédent est conservé |

PostgreSQL est bloquant car le dashboard en dépend ; Cassandra ne l'est pas car il ne sert que l'historique détaillé.

## 6. Fréquence

Toutes les **5 minutes**, aligné sur le `ttl` de 300 s du flux Dott : collecter plus souvent renverrait les mêmes données. Une exécution prend 2 à 6 s pour ~5 000 véhicules.

Volume Cassandra : ~5 000 lignes × 288 collectes/jour ≈ 1,4 M lignes/jour, bornées par le TTL de 7 jours.
