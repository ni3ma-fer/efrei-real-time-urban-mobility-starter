# Supervision technique : Prometheus et Grafana

Fichiers : [`k8s/monitoring/`](../k8s/monitoring)

La supervision tourne sur le cluster K3s, dans le namespace `monitoring`. Elle est déployée par le pipeline avec chaque release ([`deploy-release.sh`](../k8s/scripts/deploy-release.sh)), et l'étape « Vérification » contrôle que Prometheus collecte toutes ses cibles et que Grafana répond.

## Accès

| Outil | URL | Accès |
|---|---|---|
| Grafana | `http://<IP de la VM>:30300` (ex. `http://172.23.54.242:30300`) | consultation sans compte (rôle Viewer, lecture seule) ; administration avec `admin` |
| Prometheus | `http://<IP de la VM>:30090` | onglets *Status → Targets* (cibles), *Alerts* (règles) |

L'IP de la VM : `multipass info urban-mobility-k3s`. Le dashboard s'ouvre directement sur la page d'accueil de Grafana (« Urban Mobility – supervision technique »).

Le mot de passe administrateur Grafana est généré sur la VM au premier déploiement (`openssl rand`) et n'existe que dans le Secret `grafana-admin` :

```bash
kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d
```

![Cibles Prometheus](images/prometheus-cibles.jpg)

*Prometheus, Status → Target health : les 6 cibles sont `UP` (cAdvisor, kube-state-metrics, 2 pods API découverts automatiquement, node-exporter, Prometheus).*

## Ce qui est collecté

| Source | Déploiement | Ce qu'elle apporte |
|---|---|---|
| API de l'application (`/metrics`) | pods annotés `prometheus.io/scrape` | requêtes, latence, erreurs ; PostgreSQL joignable ; **état de chaque nœud Cassandra vu par le driver** ; fraîcheur de l'ingestion, taille de la flotte ([api.md](api.md#métriques-exposées-sur-metrics)) |
| kube-state-metrics v2.16 | Deployment | état des objets Kubernetes : pods prêts, réplicas disponibles, redémarrages, jobs |
| cAdvisor (intégré au kubelet) | lu via le proxy de l'API Kubernetes | CPU et mémoire de chaque conteneur |
| node-exporter v1.9 | DaemonSet (réseau de l'hôte) | CPU, mémoire, disque et charge de la VM |
| Prometheus v3.5 | Deployment + volume de 2 Go | collecte toutes les 15 s, rétention 7 jours (1,5 Go max) |

La configuration est dans [`prometheus/prometheus.yml`](../k8s/monitoring/prometheus/prometheus.yml). Prometheus découvre lui-même les pods de l'API et le nœud (`kubernetes_sd_configs`) : un pod API ajouté ou remplacé est collecté sans modifier la configuration. Côté cAdvisor, seules les séries utilisées par le dashboard sont conservées, pour limiter la mémoire sur une VM de 9 Go.

Cassandra est supervisé de deux façons indépendantes :
- **côté Kubernetes** : `kube_statefulset_status_replicas_ready{statefulset="cassandra"}`, qui compte les pods dont le port CQL répond ;
- **côté application** : `mobility_cassandra_node_up{address}`, l'état de chaque nœud tel que le voit le driver Cassandra de l'API.

Le second signal détecte un nœud que Kubernetes croit sain mais que le client ne peut plus utiliser.

## Le dashboard Grafana

« Urban Mobility – supervision technique », provisionné depuis le dépôt ([`dashboards/urban-mobility.json`](../k8s/monitoring/dashboards/urban-mobility.json)) avec la datasource Prometheus. Il est en lecture seule dans Grafana : une modification passe par Git et un déploiement.

| Rangée | Panneaux | Question à laquelle elle répond |
|---|---|---|
| Disponibilité | alertes actives, pods non prêts, pods API disponibles, nœuds Cassandra prêts (3/2/1), PostgreSQL OK/KO, âge du dernier snapshot ; état de chaque nœud Cassandra vu par l'API ; pods prêts par composant ; historique des pods prêts ; redémarrages | Un service est-il tombé ? Depuis quand ? |
| Ressources | jauges CPU / mémoire / disque de la VM, charge comparée aux vCPU, CPU et mémoire par pod | La VM ou un pod est-il en train de saturer ? |
| API | requêtes/s par code HTTP, latence p50/p95, taux d'erreurs 5xx | Les utilisateurs sont-ils servis correctement ? |
| Pipeline de données | dernière collecte OK/KO, véhicules chargés, âge du snapshot | Les données sont-elles à jour ? |

![Dashboard Grafana : disponibilité et ressources](images/grafana-disponibilite-ressources.jpg)

![Dashboard Grafana : API et pipeline](images/grafana-api-pipeline.jpg)

*Cluster sain, 04/12/2026 15:50 : aucune alerte, 3 nœuds Cassandra prêts et vus OK par l'API, dernier snapshot de 24 s, 5 043 véhicules chargés. Les creux des courbes « Pods prêts » et « Charge du nœud » correspondent aux scénarios de panne Cassandra et aux déploiements. Captures pendant une panne : [cassandra.md](cassandra.md#scénario-2--un-nœud-indisponible).*

Les seuils des tuiles suivent la gravité : vert = normal, orange = dégradé, rouge = indisponible. Exemple : 3 nœuds Cassandra prêts en vert, 2 en orange (QUORUM encore possible avec RF=3), 1 ou 0 en rouge.

## Alertes

[`prometheus/rules.yml`](../k8s/monitoring/prometheus/rules.yml), visibles dans Prometheus (*Alerts*) et comptées dans la tuile « Alertes actives ». Il n'y a pas d'Alertmanager : les alertes ne sont pas envoyées, elles servent à l'affichage.

| Alerte | Condition | Ce qu'elle signale |
|---|---|---|
| `PodNonPret` | pod en cours d'exécution mais non prêt pendant 2 min | **pod indisponible** |
| `ApiIndisponible` | aucun réplica API disponible pendant 1 min | API hors service |
| `CassandraNoeudInjoignable` | moins de 3 pods Cassandra prêts pendant 1 min | **instance Cassandra non joignable** |
| `CassandraNoeudVuDownParApi` | le driver voit un nœud hors service pendant 1 min | idem, vu par l'application |
| `PostgresInjoignable` | PostgreSQL ne répond plus à l'API | base courante indisponible |
| `IngestionEnRetard` | dernier snapshot de plus de 15 min | ETL bloqué ou en échec |
| `RedemarragesFrequents` | plus de 2 redémarrages d'un pod en 30 min | crash, OOM, sonde liveness en échec |
| `MemoireNoeudSaturee`, `CpuNoeudSature`, `DisqueNoeudPresquePlein` | > 90 % / > 90 % / > 85 % durablement | **dégradation des ressources** |

## Dashboard métier et supervision technique

| | Dashboard métier (Streamlit, port 30501) | Supervision technique (Grafana, port 30300) |
|---|---|---|
| Public | équipe opérationnelle de la flotte | équipe qui exploite la plateforme |
| Question | où sont les véhicules, lesquels ont une batterie critique, comment évolue la flotte ? | la plateforme fonctionne-t-elle, et si non, quel composant ? |
| Données | snapshots Dott et météo, via l'API (PostgreSQL + Cassandra) | métriques des pods, du cluster, des bases et de l'API, via Prometheus |
| Exemple | 412 véhicules sous 20 % de batterie dans le 11e | 1 nœud Cassandra sur 3 injoignable, latence p95 de l'API à 300 ms |

Les deux se rejoignent sur un point : la fraîcheur des données. Le dashboard métier affiche l'heure du dernier snapshot, et Grafana alerte quand ce snapshot vieillit.
