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
