# Kubernetes : VM K3s

Fichiers : [`k8s/vm/`](../k8s/vm)

Le cahier des charges prévoit un serveur distant. L'enseignant a validé une **VM locale** à la place : une VM Multipass (Hyper-V) sur le poste, avec K3s, une distribution Kubernetes certifiée CNCF. Jenkins s'y connecte en SSH exactement comme il le ferait vers un serveur distant.

## La VM

| Élément | Valeur |
|---|---|
| Nom | `urban-mobility-k3s` |
| Système | Ubuntu 24.04 LTS |
| Ressources | 4 vCPU, 9 Go de RAM, 30 Go de disque (dynamique) |
| Kubernetes | K3s v1.37.3, un nœud (control-plane + worker) |
| Réseau | « Default Switch » Hyper-V, IP attribuée par DHCP (ex. `172.23.54.242`) |

La RAM est fixée à 9 Go et non 12 : avec Jenkins et SonarQube dans Docker Desktop, il restait 11,5 Go libres sur les 32 Go du poste. Les besoins estimés sont d'environ 7 Go : K3s, 3 nœuds Cassandra avec un heap de 512 Mo, PostgreSQL, l'application, Prometheus et Grafana.

### Création

```bash
bash k8s/vm/create-vm.sh
```

Le script ([`create-vm.sh`](../k8s/vm/create-vm.sh)) ne fait rien si la VM existe déjà. Sinon il :

1. génère la clé SSH de déploiement `ci/secrets/k8s_deploy_ed25519` (ignorée par Git), dédiée à Jenkins et distincte des clés personnelles ;
2. lance la VM avec [`cloud-init.yaml`](../k8s/vm/cloud-init.yaml), qui :
   - ajoute la clé publique de déploiement à l'utilisateur `ubuntu` ;
   - règle les paramètres noyau recommandés pour Cassandra (`vm.max_map_count`, `vm.swappiness`) ;
   - installe K3s sans Traefik (accès par NodePort) et rend `kubectl` utilisable par `ubuntu` sans sudo ;
3. attend que le nœud soit `Ready` et affiche son IP.

Commandes utiles :

```bash
multipass shell urban-mobility-k3s                     # console de la VM
multipass exec urban-mobility-k3s -- kubectl get pods -A
multipass stop urban-mobility-k3s                      # libère la RAM ; multipass start pour relancer
```

## Accès de Jenkins à la VM

Jenkins tourne dans Docker Desktop (réseau WSL) et la VM dans le « Default Switch » Hyper-V. Windows ne route pas entre ces deux réseaux virtuels. Un port proxy Windows fait le lien :

```mermaid
flowchart LR
  J[Jenkins<br/>conteneur Docker] -- "SSH host.docker.internal:2222" --> H[Hôte Windows<br/>127.0.0.1:2222]
  H -- "netsh portproxy" --> V[VM K3s<br/>IP:22]
```

Mise en place, une fois, dans un PowerShell **administrateur** à la racine du dépôt :

```powershell
powershell -ExecutionPolicy Bypass -File k8s\vm\portproxy.ps1
```

La règle survit aux redémarrages. L'IP de la VM peut changer après un redémarrage du PC : il suffit alors de relancer le script, qui relit l'IP avec `multipass info`.

Côté Jenkins, tout est automatique ([`ci/.env`](../ci/.env.example)) :

| Variable | Valeur |
|---|---|
| `K8S_HOST` / `K8S_SSH_PORT` | `host.docker.internal` / `2222` |
| `K8S_SSH_USER` | `ubuntu` |
| credential `k8s-vm-ssh` | créé au démarrage de Jenkins à partir de `ci/secrets/k8s_deploy_ed25519`, monté en lecture seule ([`20-k8s-ssh-credential.groovy`](../ci/jenkins/init.groovy.d/20-k8s-ssh-credential.groovy)) |

`kubectl` s'exécute sur la VM, via SSH : le kubeconfig administrateur du cluster ne quitte pas la VM.

## Manifests

Fichiers : [`k8s/base/`](../k8s/base), assemblés par Kustomize (intégré à `kubectl`).

```mermaid
flowchart LR
  U((Utilisateur)) -- ":30501" --> D[dashboard<br/>Deployment ×1]
  U -- ":30080 /docs" --> A[api<br/>Deployment ×2]
  D -- "http://api:8000" --> A
  A --> P[(postgres<br/>StatefulSet ×1)]
  A --> C[(cassandra<br/>StatefulSet ×3)]
  E[etl<br/>CronJob */5 min] --> P
  E --> C
  E -. HTTPS .-> X[Dott GBFS<br/>Open-Meteo]
```

| Fichier | Objets | Points clés |
|---|---|---|
| [`namespace.yaml`](../k8s/base/namespace.yaml) | Namespace `urban-mobility` | tout le projet isolé dans un namespace |
| [`configmap.yaml`](../k8s/base/configmap.yaml) | ConfigMap `mobility-config` | configuration non sensible ; Cassandra RF=3, écriture `LOCAL_QUORUM`, lecture `LOCAL_ONE` |
| [`postgres.yaml`](../k8s/base/postgres.yaml) | Service, StatefulSet | volume persistant 2 Gi ; probes `pg_isready` |
| [`cassandra.yaml`](../k8s/base/cassandra.yaml) | Service headless, PodDisruptionBudget, StatefulSet ×3 | noms DNS stables `cassandra-N.cassandra` ; démarrage ordonné ; volume 3 Gi par nœud ; heap 512 Mo ; `nodetool drain` à l'arrêt |
| [`api.yaml`](../k8s/base/api.yaml) | Service NodePort 30080, Deployment ×2 | startup + liveness `/api/health/live` (2 min 30 accordées au démarrage, le temps que PostgreSQL soit prêt), readiness `/api/health` (503 si PostgreSQL absent) ; mise à jour sans interruption (`maxUnavailable: 0`) ; annotations Prometheus |
| [`dashboard.yaml`](../k8s/base/dashboard.yaml) | Service NodePort 30501, Deployment ×1 | probes `/_stcore/health` ; consomme `http://api:8000` |
| [`etl-cronjob.yaml`](../k8s/base/etl-cronjob.yaml) | CronJob `*/5 * * * *` | `concurrencyPolicy: Forbid` (jamais deux collectes simultanées), durée max 4 min |
| [`kustomization.yaml`](../k8s/base/kustomization.yaml) | | namespace, labels communs, tag d'image par défaut |

### Ressources

| Composant | Requêtes | Limite mémoire |
|---|---|---|
| Cassandra (×3) | 250m CPU, 1 Gi | 1,5 Gi |
| PostgreSQL | 100m, 128 Mi | 512 Mi |
| API (×2) | 100m, 192 Mi | 512 Mi |
| Dashboard | 100m, 256 Mi | 768 Mi |
| ETL (pendant la collecte) | 100m, 192 Mi | 512 Mi |

Pas de limite CPU : sur un nœud unique, elle ne ferait que ralentir les pods sans protéger les autres. Les limites mémoire empêchent un pod de faire tomber la VM.

### Sécurité

- Le mot de passe PostgreSQL est dans le Secret `mobility-db`, **créé sur la VM** au premier déploiement avec une valeur aléatoire (`openssl rand`). Il n'existe ni dans Git, ni dans Jenkins, ni dans les images.
- Les conteneurs applicatifs tournent sans root (uid 10001), sans élévation de privilèges, sans capacités Linux, avec le profil seccomp par défaut ; système de fichiers en lecture seule pour l'API et l'ETL.

### Limite connue

Les 3 nœuds Cassandra sont sur le même nœud Kubernetes (la VM). Le cluster tolère la perte d'un ou deux **pods** Cassandra, pas la perte de la VM. Sur un vrai cluster, une règle d'anti-affinité placerait chaque nœud Cassandra sur une machine différente.

## Déploiement

Chaque déploiement est une **release** identifiée par le tag d'image `<version>-<commit>` :

1. Jenkins ([`ci/scripts/deploy.sh`](../ci/scripts/deploy.sh)) copie `k8s/base` et `k8s/scripts` du commit dans `~/urban-mobility/releases/<tag>/` sur la VM ;
2. [`deploy-release.sh`](../k8s/scripts/deploy-release.sh), exécuté sur la VM :
   - génère un overlay Kustomize qui fixe le tag des 3 images ;
   - crée le namespace et, s'il n'existe pas, le Secret ;
   - applique les manifests (`kubectl apply -k`) et note la release dans l'historique des Deployments (`change-cause`) ;
   - attend PostgreSQL, Cassandra (nœud par nœud), l'API et le dashboard ;
   - enregistre la release dans `~/urban-mobility/current` et `releases.log`.

Les dossiers de release restent sur la VM : on peut redéployer n'importe quelle version précédente avec ses propres manifests (voir [rollback.md](rollback.md)).

### Vérification

[`verify-release.sh`](../k8s/scripts/verify-release.sh), lancé par l'étape Jenkins « Vérification », échoue au premier contrôle non satisfait :

1. l'API, le dashboard et le CronJob utilisent les images de la release, tous les pods sont prêts ;
2. `nodetool status` : 3 nœuds Cassandra `UN` (Up/Normal) ;
3. une collecte ETL lancée à partir du CronJob se termine ;
4. `/api/health` répond `ok` (PostgreSQL et Cassandra), la dernière ingestion est un succès et `/api/kpis` contient des véhicules ;
5. le dashboard répond.

### Premier déploiement (04/12/2026)

Release `1.0.0-3a186d1` : 5 min 13 s (téléchargement des images, puis les 3 nœuds Cassandra l'un après l'autre). Vérification :

```
  OK   api : naimfer/mobility-api:1.0.0-3a186d1, 2/2 pods prêts
  OK   dashboard : naimfer/mobility-dashboard:1.0.0-3a186d1, 1/1 pods prêts
  OK   CronJob etl : naimfer/mobility-etl:1.0.0-3a186d1
  OK   Cassandra : 3 nœuds UN
  OK   collecte ETL etl-verify-1-0-0-3a186d1-1796387180 terminée
  OK   API http://127.0.0.1:30080/api/health : {"status":"ok","version":"1.0.0","postgres":"ok","cassandra":"ok",...}
  OK   dernière ingestion réussie, 4976 véhicules
  OK   dashboard http://127.0.0.1:30501
```

Keyspace `mobility` : `NetworkTopologyStrategy`, `datacenter1: 3` ; `nodetool status mobility` : chaque nœud possède 100 % des données (propriété effective), soit 3 copies.

### Accès

![Dashboard métier servi par le cluster K3s](images/dashboard-k3s.jpg)

*Dashboard servi par K3s (`http://172.23.54.242:30501`), release `1.0.0-11538b6` : données de 15:50, API, PostgreSQL et Cassandra OK, 5 043 véhicules dont 482 sous 20 % de batterie.*

Depuis le PC, avec l'IP de la VM (`multipass list`) :

| Service | URL |
|---|---|
| Dashboard | `http://<IP>:30501` |
| API (Swagger) | `http://<IP>:30080/docs` |
| Grafana (supervision) | `http://<IP>:30300` ([monitoring.md](monitoring.md)) |
| Prometheus | `http://<IP>:30090` |
