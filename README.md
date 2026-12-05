# Real-Time Urban Mobility Intelligence

Projet individuel EFREI M2 DE2 — Intégration et déploiement continu.

Supervision de la flotte de vélos électriques Dott à Paris : un pipeline collecte toutes les 5 minutes l'état des ~5 000 véhicules (flux GBFS) et la météo (Open-Meteo). Il stocke l'état courant dans PostgreSQL et l'historique dans Cassandra (3 nœuds, RF=3). Une API FastAPI l'expose à un tableau de bord Streamlit. Jenkins teste, analyse (SonarQube), construit et publie les images sur Docker Hub, puis déploie sur un cluster Kubernetes (K3s) et vérifie le déploiement ; en cas d'échec, il revient automatiquement à la release précédente. Prometheus et Grafana supervisent le cluster.

Dépôt de départ : [Santoudllo/efrei-real-time-urban-mobility-starter](https://github.com/Santoudllo/efrei-real-time-urban-mobility-starter) · branche de travail : `dev`

**Démonstration et rapport**
- [Vidéo de démonstration (5 min)](docs/video/demo-urban-mobility.mp4) : un `git push` déclenche le pipeline, puis Jenkins, SonarQube, Docker Hub, le cluster K3s, le dashboard, Grafana et Prometheus ; en fin de vidéo, l'architecture, la résilience Cassandra et l'historique des rollbacks
- [Rapport en captures commentées (PDF)](docs/rapport-captures.pdf) : la plateforme en fonctionnement, composant par composant

## Deux façons de lancer le projet

| | Option A : local | Option B : chaîne complète |
|---|---|---|
| Contenu | toute l'application dans Docker Compose (PostgreSQL, Cassandra 1 nœud, API, ETL, dashboard) | VM Kubernetes (K3s) avec Cassandra 3 nœuds, Jenkins, SonarQube, Docker Hub, Prometheus et Grafana |
| Durée | ~5 min | ~45 min la première fois |
| Pour | essayer l'application, lancer les tests | le projet tel qu'évalué : pipeline CI/CD jusqu'au cluster |

## 0. Prérequis

| Outil | Version testée | Vérifier avec |
|---|---|---|
| Windows 10/11 **Pro** (Hyper-V activé, requis par Multipass) | Windows 11 Pro | `Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V` (PowerShell admin) |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) (moteur WSL 2) | 4.x | `docker version` |
| [Git pour Windows](https://git-scm.com/download/win) (fournit Git Bash et `ssh-keygen`) | 2.4x | `git --version` |
| [Python](https://www.python.org/downloads/) | 3.12 ou plus | `python --version` |
| [Multipass](https://canonical.com/multipass) (option B) | 1.14 | `multipass version` |

Pour l'option B : 16 Go de RAM conseillés (la VM en prend 9, Jenkins et SonarQube environ 3), 4 cœurs, 40 Go de disque libre, un compte [Docker Hub](https://hub.docker.com).

Les commandes `bash` se lancent dans **Git Bash**, les commandes `powershell` dans PowerShell.

## 1. Récupérer le code

```bash
git clone https://github.com/ni3ma-fer/efrei-real-time-urban-mobility-starter.git
cd efrei-real-time-urban-mobility-starter
git checkout dev
```

**Avec votre propre fork et votre compte Docker Hub** (option B) : avant l'étape B3, modifiez deux lignes de `ci/.env.example` :

```
DOCKERHUB_NAMESPACE=<votre utilisateur Docker Hub>
GIT_REPO_URL=https://github.com/<vous>/efrei-real-time-urban-mobility-starter.git
```

## Option A : lancer l'application en local

```bash
cp .env.example .env
# éditer .env : remplacer POSTGRES_PASSWORD=change-me par un mot de passe de votre choix
docker compose up -d --build
```

Le premier démarrage prend 2 à 3 minutes (Cassandra est lent à démarrer). Ensuite :

| Quoi | Où |
|---|---|
| Dashboard | http://localhost:8501 |
| API, Swagger UI | http://localhost:8000/docs (ReDoc : http://localhost:8000/redoc) |
| Santé | http://localhost:8000/api/health : `"status":"ok"` quand tout répond |
| Collecte | la première ~1 min après le démarrage de Cassandra, puis toutes les 5 min : `docker compose logs -f etl` |

Arrêter : `docker compose down` (ajouter `-v` pour effacer aussi les données).

### Tests

```bash
python -m venv .venv
source .venv/Scripts/activate        # Linux/macOS : source .venv/bin/activate
pip install -r requirements/dev.txt
pytest --cov                         # 205 tests ; échoue sous 80 % de couverture
```

## Option B : chaîne CI/CD complète jusqu'au cluster

Résultat : chaque push sur `dev` est testé, analysé par SonarQube, construit, publié sur Docker Hub, déployé sur K3s puis vérifié ; en cas d'échec, Jenkins revient seul à la release précédente.

```
push GitHub → Jenkins (PC) → tests → SonarQube + Quality Gate → images Docker → Docker Hub
            → SSH vers la VM → K3s (application + supervision) → vérification → (rollback si échec)
```

### B1. Créer la VM Kubernetes (~10 min)

```bash
bash k8s/vm/create-vm.sh
```

Le script crée la VM `urban-mobility-k3s` (Ubuntu 24.04, 4 vCPU, 9 Go, 30 Go), installe K3s et génère la clé SSH de déploiement dans `ci/secrets/` (ignoré par Git). Il ne fait rien si la VM existe déjà.

**Vérifier :** le script se termine par le nœud `Ready` et l'IP de la VM. À tout moment :

```bash
multipass exec urban-mobility-k3s -- kubectl get nodes      # STATUS = Ready
multipass info urban-mobility-k3s                           # ligne IPv4 = IP de la VM
```

### B2. Ouvrir l'accès de Jenkins à la VM

Jenkins tourne dans Docker Desktop et ne voit pas le réseau de la VM : une redirection de port Windows fait le lien (`127.0.0.1:2222` → VM:22). Dans un PowerShell **lancé en administrateur**, à la racine du dépôt :

```powershell
powershell -ExecutionPolicy Bypass -File k8s\vm\portproxy.ps1
```

**Vérifier :** `Test-NetConnection 127.0.0.1 -Port 2222` → `TcpTestSucceeded : True`.

### B3. Installer Jenkins et SonarQube (~5 à 10 min)

```bash
python ci/bootstrap.py
```

En une commande (relançable sans risque) :
1. crée `ci/.env` à partir de `ci/.env.example`, avec des mots de passe générés ;
2. démarre SonarQube, change son mot de passe admin, crée le projet, le Quality Gate bloquant « Urban Mobility », le webhook vers Jenkins et le token d'analyse ;
3. construit et démarre Jenkins, configuré par code (JCasC) avec ses deux jobs : `urban-mobility` (pipeline) et `urban-mobility-rollback`.

**Vérifier :** http://localhost:8080 (Jenkins) et http://localhost:9000 (SonarQube) affichent leur page de connexion. Utilisateur `admin` pour les deux ; les mots de passe sont dans `ci/.env` et ne sont jamais affichés. Pour copier celui de Jenkins dans le presse-papiers :

```powershell
(Select-String -Path ci\.env -Pattern '^JENKINS_ADMIN_PASSWORD=').Line.Split('=',2)[1] | Set-Clipboard
```

(même commande avec `SONAR_ADMIN_PASSWORD` pour SonarQube).

### B4. Donner à Jenkins l'accès à Docker Hub (seule saisie manuelle)

1. Sur https://hub.docker.com : **Account settings › Personal access tokens › Generate new token**, droits **Read & Write**. Copier le token.
2. Dans Jenkins : **Administrer Jenkins › Credentials › System › Global credentials › Add Credentials** :
   - Kind : **Username with password**
   - Username : votre utilisateur Docker Hub
   - Password : le token
   - ID : **`dockerhub`** (exactement)

Les deux autres credentials (`k8s-vm-ssh`, `sonar-token`) sont créés automatiquement au démarrage de Jenkins.

### B5. Lancer le pipeline

Jenkins scrute la branche `dev` toutes les 2 minutes : un `git push` suffit. Pour lancer tout de suite : Jenkins › `urban-mobility` › **Lancer un build** (*Build Now*).

Étapes : Checkout → Préparation → Tests → Analyse SonarQube → Quality Gate → Build Docker → Publication Docker Hub → Déploiement K3s → Vérification. Le premier build est plus long (images de base à télécharger, Cassandra 3 nœuds à initialiser) ; ensuite, environ 3 minutes.

**Vérifier :** toutes les étapes en vert, et le journal de l'étape « Vérification » se termine par 10 lignes `OK` (pods, images, Cassandra 3 nœuds `UN`, collecte ETL réelle, API, dashboard, Prometheus, Grafana) puis `Finished: SUCCESS`.

Au premier déploiement, les mots de passe de PostgreSQL et de Grafana sont générés sur la VM (Secrets Kubernetes) : ils n'existent ni dans Git ni dans Jenkins.

### B6. Utiliser la plateforme

Remplacer `<IP>` par l'IP de la VM (`multipass info urban-mobility-k3s`) :

| Service | URL | Accès |
|---|---|---|
| Dashboard métier | `http://<IP>:30501` | libre |
| API, Swagger UI | `http://<IP>:30080/docs` | libre |
| Grafana (supervision) | `http://<IP>:30300` | consultation libre ; admin : `kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' \| base64 -d` sur la VM |
| Prometheus | `http://<IP>:30090` | libre |
| Jenkins | http://localhost:8080 | `admin`, mot de passe dans `ci/.env` |
| SonarQube | http://localhost:9000/dashboard?id=urban-mobility | `admin`, mot de passe dans `ci/.env` |

Images publiées, taguées `<version>-<commit>` (ex. `1.0.0-41bbe9b`) et `latest` : [mobility-api](https://hub.docker.com/r/naimfer/mobility-api), [mobility-etl](https://hub.docker.com/r/naimfer/mobility-etl), [mobility-dashboard](https://hub.docker.com/r/naimfer/mobility-dashboard).

Inspecter le cluster depuis la VM :

```bash
multipass shell urban-mobility-k3s
kubectl -n urban-mobility get pods,svc,cronjob             # application
kubectl -n monitoring get pods                             # supervision
kubectl -n urban-mobility exec cassandra-0 -- nodetool status mobility   # 3 nœuds UN, RF=3
cat ~/urban-mobility/releases.log                          # releases déployées
```

### B7. Démonstrations

**Cohérence Cassandra (ONE / QUORUM / ALL)**, 5 scénarios dont nœuds arrêtés ; le script remet le cluster en état à la fin ([cassandra.md](docs/cassandra.md)) :

```bash
multipass transfer k8s/cassandra/consistency-lab.sh urban-mobility-k3s:/tmp/
multipass exec urban-mobility-k3s -- bash /tmp/consistency-lab.sh 1 2 3    # ou sans argument : les 5
```

**Rollback manuel** ([rollback.md](docs/rollback.md)) : Jenkins › `urban-mobility-rollback` › **Lancer un build avec des paramètres**, `TARGET_TAG` = un tag déjà déployé (ex. `1.0.0-41bbe9b`) ou vide pour la release précédente. Sans Jenkins, sur la VM : `bash ~/urban-mobility/bin/rollback.sh [tag]`.

### Arrêter et relancer (après un redémarrage du PC)

Arrêter :

```bash
docker compose -f ci/docker-compose.yml --env-file ci/.env stop
multipass stop urban-mobility-k3s
```

Relancer, dans cet ordre :

1. Démarrer Docker Desktop.
2. `multipass start urban-mobility-k3s`, puis noter l'IP : `multipass info urban-mobility-k3s`.
3. **Si l'IP a changé**, relancer `k8s\vm\portproxy.ps1` en administrateur (étape B2).
4. `docker compose -f ci/docker-compose.yml --env-file ci/.env up -d`
5. Attendre 2 à 3 minutes que les pods soient prêts : `multipass exec urban-mobility-k3s -- kubectl -n urban-mobility get pods`.

### Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| Étape « Déploiement K3s » : `Connection refused` / `timed out` en SSH | IP de la VM changée ou redirection absente | étape B2 |
| Étape « Publication Docker Hub » : `unauthorized` | credential `dockerhub` absent, ID différent ou token sans droit d'écriture | étape B4 |
| Étape « Quality Gate » en échec | couverture < 80 %, duplication > 3 % ou nouveau bug | lire le détail sur SonarQube ; c'est le comportement attendu |
| Build rouge après « Déploiement » avec `rollback automatique` | release refusée (ou VM saturée pendant le déploiement) | le service a été remis sur la release précédente et vérifié ; relancer le build une fois la VM au calme ([rollback.md](docs/rollback.md)) |
| Dashboard ou API ne répondent pas | pods en cours de démarrage | `kubectl -n urban-mobility get pods` : attendre `1/1 Running` |
| Un nœud Cassandra reste arrêté après une démo interrompue | script de démo coupé | `kubectl -n urban-mobility scale statefulset/cassandra --replicas=3` puis, si besoin, `kubectl -n urban-mobility exec cassandra-N -- nodetool enablegossip` |
| `multipass` : « launch failed » | Hyper-V désactivé | activer Hyper-V (Windows Pro), redémarrer |

## Organisation

| Dossier | Contenu |
|---|---|
| [`mobility/`](mobility) | code applicatif : règles métier (`domain/`), ETL (`etl/`), stockage (`storage/`), API (`api/`) |
| [`starter/`](starter) | clients Dott et Open-Meteo fournis par le starter kit, réutilisés par l'ETL |
| [`frontend/`](frontend) | dashboard Streamlit |
| [`tests/`](tests) | tests unitaires et API (pytest) |
| [`docker/`](docker) | Dockerfiles (`api`, `etl`, `dashboard`) |
| [`ci/`](ci) | Jenkins et SonarQube (Docker, configuration as code) ; pipeline : [`Jenkinsfile`](Jenkinsfile) |
| [`database/`](database) | schémas PostgreSQL et Cassandra exportés |
| [`k8s/`](k8s) | manifests Kubernetes |
| [`monitoring/`](monitoring) | correspondance indicateurs attendus / dashboard (manifests dans [`k8s/monitoring/`](k8s/monitoring)) |
| [`docs/`](docs) | documentation détaillée |

## Documentation

- [Architecture](docs/architecture.md)
- [Pipeline ETL](docs/data-pipeline.md) : sources, nettoyage, règles métier, stratégie d'alimentation
- [Stockage](docs/stockage.md) : PostgreSQL, Cassandra, modèle de données
- [API](docs/api.md) : endpoints, filtres, erreurs, métriques
- [Dashboard](docs/dashboard.md) : KPI, graphiques, carte, filtres, cas d'usage batterie < 20 %
- [CI/CD](docs/ci-cd.md) : Jenkins, SonarQube, Quality Gate, publication Docker Hub
- [Kubernetes](docs/kubernetes.md) : VM K3s, manifests, accès de Jenkins
- [Cassandra : réplication et cohérence](docs/cassandra.md) : RF=3, scénarios ONE/QUORUM/ALL
- [Supervision](docs/monitoring.md) : Prometheus, Grafana, alertes
- [Rollback](docs/rollback.md) : retour à une release précédente, automatique ou manuel, et tests réels
- [Configuration](docs/configuration.md) : variables d'environnement
- [Tests et qualité](docs/tests-qualite.md)
- [Conformité au cahier des charges](docs/conformite.md) : état de chaque exigence
- [Rapport en captures commentées (PDF)](docs/rapport-captures.pdf) : la plateforme en fonctionnement, composant par composant
- [Vidéo de démonstration (MP4, 5 min)](docs/video/demo-urban-mobility.mp4)

## Sécurité

Aucun secret n'est versionné : `.env` est ignoré par Git et exclu des images (`.dockerignore`). Sur Kubernetes, le mot de passe PostgreSQL est un Secret créé hors du dépôt ; dans Jenkins, les accès Docker Hub, SonarQube et SSH sont des credentials Jenkins.

## Sources de données

- Dott GBFS Paris : https://gbfs.api.ridedott.com/public/v2/paris/gbfs.json (public, sans clé)
- Open-Meteo : https://api.open-meteo.com/v1/forecast — données météo [Open-Meteo.com](https://open-meteo.com/), licence CC BY 4.0
