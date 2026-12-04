# Rollback

Fichiers : [`k8s/scripts/rollback.sh`](../k8s/scripts/rollback.sh), [`ci/scripts/rollback.sh`](../ci/scripts/rollback.sh), [`ci/Jenkinsfile.rollback`](../ci/Jenkinsfile.rollback), bloc `post { failure }` du [`Jenkinsfile`](../Jenkinsfile)

Un rollback redéploie une release **déjà passée en production**, avec ses propres manifests et ses propres images, puis lui applique les mêmes contrôles qu'après un déploiement. Il existe trois façons de le déclencher :

| Déclenchement | Quand | Commande |
|---|---|---|
| Automatique | le déploiement ou la vérification d'un build échoue | aucune : bloc `post { failure }` du Jenkinsfile |
| Manuel, Jenkins | un problème est constaté après coup | job `urban-mobility-rollback`, paramètre `TARGET_TAG` |
| Manuel, sur la VM | Jenkins indisponible | `bash ~/urban-mobility/bin/rollback.sh [tag]` |

## Ce qui rend le rollback possible

**Tags immuables.** Chaque build publie `naimfer/mobility-<composant>:<version>-<commit>`, par exemple `1.0.0-c7331c0`. Ce tag n'est jamais réécrit (seul `latest` bouge), donc l'image d'une ancienne release est toujours sur Docker Hub.

**Un dossier par release sur la VM.** Jenkins copie `k8s/base` et `k8s/scripts` dans `~/urban-mobility/releases/<tag>/` avant de déployer. Une release revient avec **ses** manifests : si un commit ultérieur a modifié une sonde ou une ressource, le rollback restaure aussi cette configuration, pas seulement l'image.

**Un journal des releases.** `~/urban-mobility/releases.log` reçoit une ligne quand le déploiement est allé jusqu'au bout (tous les rollouts terminés). Une release dont les pods ne démarrent pas n'y entre jamais. Une release qui démarre mais échoue à la vérification y entre ; le rollback automatique l'inscrit alors dans `failed-releases.log`, et « la précédente » ne la choisit plus. Elle reste accessible avec un tag explicite.

```
~/urban-mobility/
├── releases/
│   ├── 1.0.0-3a186d1/        base/ (manifests), scripts/, overlay/ (images du tag)
│   ├── 1.0.0-c7331c0/
│   └── …
├── bin/                      rollback.sh, verify-release.sh, deploy-release.sh (dernière version)
├── current                   release en service
├── releases.log              date + tag de chaque déploiement terminé
├── failed-releases.log       releases écartées par le rollback automatique
└── rollbacks.log             date + cible + release écartée de chaque rollback
```

**Pas de coupure pendant un déploiement raté.** Les Deployments `api` et `dashboard` utilisent `maxUnavailable: 0` : les anciens pods ne sont arrêtés qu'une fois les nouveaux prêts. Si la nouvelle image ne démarre pas, l'ancienne continue de servir.

**Les données ne sont pas touchées.** PostgreSQL et Cassandra sont des StatefulSets avec volumes persistants ; un rollback ne change que les images applicatives et la configuration. Les schémas sont créés de façon idempotente (`create_all` SQLAlchemy pour PostgreSQL, `CREATE … IF NOT EXISTS` pour Cassandra) et aucune release n'a encore fait de migration destructive. Une future migration de schéma devrait rester compatible avec la release précédente pour que ce rollback reste sûr.

## Déroulé d'un rollback

[`rollback.sh`](../k8s/scripts/rollback.sh), exécuté sur la VM :

1. résout la cible : un tag explicite, ou `previous` = la dernière release de `releases.log` qui n'est ni la release écartée, ni dans `failed-releases.log` (si une release à écarter est passée en argument, elle y est ajoutée) ;
2. vérifie que le dossier `releases/<cible>/` existe ;
3. lance le `deploy-release.sh` **de la release cible** (ses manifests, ses images) et attend tous les rollouts ;
4. annote les Deployments `kubernetes.io/change-cause="rollback vers <cible>"` et ajoute une ligne à `rollbacks.log` ;
5. exécute `verify-release.sh <cible>` : images et pods prêts, 3 nœuds Cassandra `UN`, une collecte ETL complète, `/api/health` à `ok`, dernière ingestion réussie, dashboard joignable.

Un rollback qui ne passe pas la vérification sort en erreur : le job Jenkins est rouge.

## Rollback automatique

Dans le [Jenkinsfile](../Jenkinsfile), l'étape « Déploiement K3s » positionne `DEPLOY_STARTED=true`. Si le build échoue ensuite (rollout qui n'aboutit pas, vérification en échec), le bloc `post { failure }` appelle :

```
ci/scripts/rollback.sh previous <tag du build>
```

Le tag du build est passé comme release à écarter : on revient à la dernière release saine. Le build reste **rouge** : le rollback rétablit le service, mais l'équipe doit savoir que la nouvelle version n'est pas passée. Un échec avant le déploiement (tests, Quality Gate, build) ne déclenche rien, puisque le cluster n'a pas été touché.

## Rollback manuel depuis Jenkins

Job **`urban-mobility-rollback`** (créé par JCasC, [`ci/Jenkinsfile.rollback`](../ci/Jenkinsfile.rollback)) :

1. Jenkins → `urban-mobility-rollback` → **Build with Parameters** ;
2. `TARGET_TAG` : le tag voulu (ex. `1.0.0-c7331c0`), ou vide pour la release précédente ;
3. **Build**. Le nom du build affiche la cible (`#2 → 1.0.0-c7331c0`).

Les tags disponibles sont les noms des builds du job `urban-mobility` (`#7 1.0.0-c7331c0`) ou le contenu de `releases.log`. Le paramètre est validé (`^[0-9A-Za-z.\-]+$`) avant d'être transmis en SSH.

Pour revenir ensuite à la dernière version (roll forward), on relance le même job avec le tag le plus récent, ou on relance le dernier build du pipeline principal.

## Rollback manuel sur la VM

Si Jenkins est indisponible :

```bash
multipass shell urban-mobility-k3s          # ou ssh ubuntu@<ip-vm>
cat ~/urban-mobility/releases.log           # releases disponibles
bash ~/urban-mobility/bin/rollback.sh                  # release précédente
bash ~/urban-mobility/bin/rollback.sh 1.0.0-c7331c0    # release précise
```

### Dernier recours : `kubectl rollout undo`

Si même les scripts posent problème, Kubernetes garde l'historique des Deployments (motif visible grâce à l'annotation `change-cause`) :

```bash
kubectl -n urban-mobility rollout history deployment/api
kubectl -n urban-mobility rollout undo deployment/api            # révision précédente
kubectl -n urban-mobility rollout undo deployment/dashboard
```

Ce retour ne concerne que l'image et le pod template d'un Deployment : il ne touche ni le CronJob ETL, ni la ConfigMap, ni `releases.log`. Il faut ensuite refaire un rollback complet par script pour remettre tout le cluster dans un état cohérent.

## Tests réels

Huit rollbacks réels ont eu lieu le 04/12/2026 sur la VM K3s : quatre incidents d'infrastructure (sections 1, 5 et 7), un défaut du contrôle de vérification (section 6), deux tests provoqués et le retour à la dernière version. Les heures sont en heure de Paris.

### 1. Incident réel : rollback automatique au build #9

Le build #9 (`1.0.0-0dc9d40`) a déployé la release sans erreur, puis l'étape « Vérification » a échoué : la collecte ETL de contrôle n'a pas terminé en 240 s.

```
[deploy 14:03:41] Déploiement de la release 1.0.0-0dc9d40
[deploy 14:08:13] Release 1.0.0-0dc9d40 déployée
  OK   Cassandra : 3 nœuds UN
  ÉCHEC collecte ETL etl-verify-1-0-0-0dc9d40-1796389941 non terminée      ← 14:17:07
[rollback] Retour à la release 1.0.0-79dfe3e (release écartée : 1.0.0-0dc9d40)
[deploy 14:17:34] Déploiement de la release 1.0.0-79dfe3e
[deploy 14:20:33] Release 1.0.0-79dfe3e déployée
  OK   api : naimfer/mobility-api:1.0.0-79dfe3e, 2/2 pods prêts
  OK   collecte ETL etl-verify-1-0-0-79dfe3e-1796390443 terminée
  OK   API http://127.0.0.1:30080/api/health : {"status":"ok", … "postgres":"ok","cassandra":"ok" …}
  OK   dernière ingestion réussie, 5031 véhicules
[rollback 14:21:16] Rollback vers 1.0.0-79dfe3e terminé et vérifié
Finished: FAILURE
```

**Cause.** Pendant le déploiement, la VM a saturé (charge moyenne 15 pour 4 vCPU, nœud brièvement `NotReady`). La sonde `pg_isready` de PostgreSQL, avec le délai par défaut de 1 s, a expiré plusieurs fois : Kubernetes a redémarré PostgreSQL deux fois, et les collectes ETL lancées à ce moment ont dépassé leur délai.

**Correction** (commit `6a3de9d`, build #10 vert) : `timeoutSeconds` de 5 à 10 s sur les sondes PostgreSQL, API et dashboard, et `failureThreshold: 6` sur la liveness PostgreSQL. Une base qui répond lentement pendant un pic de charge n'est plus redémarrée.

Le rollback a fait ce qu'on attendait : service rétabli et vérifié en 4 minutes, sans intervention, et build rouge pour signaler que `0dc9d40` n'était pas passé.

### 2. Release défectueuse : rollback automatique sans interruption

**Protocole.** Déploiement d'une release `1.0.0-defect0` dont les images n'existent pas sur Docker Hub, avec le même enchaînement que Jenkins (`ci/scripts/deploy.sh`, puis `ci/scripts/rollback.sh previous 1.0.0-defect0` en cas d'échec). Pendant toute la durée, une sonde lancée depuis le poste appelle `GET /api/health` (NodePort 30080) toutes les 2 secondes.

État des pods une minute après le lancement : les nouveaux pods ne démarrent pas, les anciens servent toujours.

```
POD                          IMAGE                                      READY   WAIT
api-5ff8597457-dkrfz         naimfer/mobility-api:1.0.0-6a3de9d         true    <none>
api-5ff8597457-qzr57         naimfer/mobility-api:1.0.0-6a3de9d         true    <none>
api-75b4d98b6-67bmj          naimfer/mobility-api:1.0.0-defect0         false   ErrImagePull
dashboard-599b7b4c4f-mcpx4   naimfer/mobility-dashboard:1.0.0-defect0   false   ErrImagePull
dashboard-8b4fdcdfd-ffmkt    naimfer/mobility-dashboard:1.0.0-6a3de9d   true    <none>
```

Journal :

```
=== 14:36:08 Déploiement de la release défectueuse 1.0.0-defect0
[deploy 14:36:09] Déploiement de la release 1.0.0-defect0
Waiting for deployment "api" rollout to finish: 1 out of 2 new replicas have been updated...
error: timed out waiting for the condition
=== 14:41:11 Échec du déploiement détecté -> rollback automatique
[rollback 14:41:12] Retour à la release 1.0.0-6a3de9d (release écartée : 1.0.0-defect0)
  avant : naimfer/mobility-api:1.0.0-defect0
deployment "api" successfully rolled out
deployment "dashboard" successfully rolled out
  OK   api : naimfer/mobility-api:1.0.0-6a3de9d, 2/2 pods prêts
  OK   dashboard : naimfer/mobility-dashboard:1.0.0-6a3de9d, 1/1 pods prêts
  OK   CronJob etl : naimfer/mobility-etl:1.0.0-6a3de9d
  OK   Cassandra : 3 nœuds UN
  OK   collecte ETL etl-verify-1-0-0-6a3de9d-1796391676 terminée
  OK   API http://127.0.0.1:30080/api/health : {"status":"ok", …}
  OK   dernière ingestion réussie, 5060 véhicules
  OK   dashboard http://127.0.0.1:30501
[rollback 14:41:25] Rollback vers 1.0.0-6a3de9d terminé et vérifié
=== Sonde : 148 requêtes, 0 hors 200
```

**Résultat.** 148 requêtes de 14:36:08 à 14:41:24, toutes en 200 : aucune interruption de l'API. Le rollback a pris 13 secondes, vérification comprise, car les anciens pods n'avaient jamais été arrêtés (`maxUnavailable: 0`). `1.0.0-defect0` n'apparaît pas dans `releases.log`.

Le délai de détection (5 minutes) est le `--timeout=300s` des `rollout status`. Il peut être réduit avec `progressDeadlineSeconds` sur les Deployments, mais il doit rester supérieur au temps de démarrage normal d'un pod sur la VM.

### 3. Rollback manuel depuis Jenkins vers une release ancienne

**Protocole.** Job `urban-mobility-rollback` lancé avec `TARGET_TAG=1.0.0-c7331c0`, alors que `1.0.0-6a3de9d` est en service. Même sonde `GET /api/health` toutes les 2 secondes.

```
#1 → 1.0.0-c7331c0                                    SUCCESS, 5 min 50 s
[rollback 14:50:49] Retour à la release 1.0.0-c7331c0 (release écartée : 1.0.0-6a3de9d)
  avant : naimfer/mobility-api:1.0.0-6a3de9d
[deploy 14:51:21] Déploiement de la release 1.0.0-c7331c0
deployment "api" successfully rolled out
deployment "dashboard" successfully rolled out
[deploy 14:54:15] Release 1.0.0-c7331c0 déployée
  OK   api : naimfer/mobility-api:1.0.0-c7331c0, 2/2 pods prêts
  OK   dashboard : naimfer/mobility-dashboard:1.0.0-c7331c0, 1/1 pods prêts
  OK   CronJob etl : naimfer/mobility-etl:1.0.0-c7331c0
  OK   Cassandra : 3 nœuds UN
  OK   collecte ETL etl-verify-1-0-0-c7331c0-1796392458 terminée
  OK   API http://127.0.0.1:30080/api/health : {"status":"ok", …}
  OK   dernière ingestion réussie, 5046 véhicules
  OK   dashboard http://127.0.0.1:30501
[rollback 14:54:28] Rollback vers 1.0.0-c7331c0 terminé et vérifié
Finished: SUCCESS

=== Sonde : 100 requêtes, 5 hors 200
14:51:41 503
14:51:44 503
14:51:47 000
14:51:53 000
14:51:58 000
```

**Résultat.** Les images **et** les manifests de `c7331c0` sont revenus, y compris ses anciennes sondes PostgreSQL (délai de 1 s), puisque `c7331c0` est antérieure au correctif `6a3de9d`. Le pod template du StatefulSet `postgres` a donc changé et PostgreSQL a redémarré. Pendant ces 17 secondes environ, l'API a répondu `503` (sa readiness exige PostgreSQL) puis a été retirée du Service (`000`, aucun pod prêt).

C'est le prix d'un rollback qui restaure aussi la configuration : revenir à une release dont les manifests des bases diffèrent redémarre ces bases. Un rollback entre deux releases aux manifests de bases identiques (cas du test 2) ne coupe pas le service.

### 4. Retour à la dernière version (roll forward)

Même job, `TARGET_TAG=1.0.0-6a3de9d` :

```
#2 → 1.0.0-6a3de9d                                    SUCCESS, 2 min 45 s
[rollback 14:55:12] Retour à la release 1.0.0-6a3de9d (release écartée : 1.0.0-c7331c0)
[deploy 14:57:35] Release 1.0.0-6a3de9d déployée
  OK   api : naimfer/mobility-api:1.0.0-6a3de9d, 2/2 pods prêts
  …
  OK   dernière ingestion réussie, 5031 véhicules
[rollback 14:57:53] Rollback vers 1.0.0-6a3de9d terminé et vérifié

=== Sonde : 86 requêtes, 3 hors 200          (14:55:15 → 14:55:25, redémarrage de PostgreSQL)
```

### 5. Second incident réel : K3s redémarré pendant le build #11

Build #11 (`1.0.0-df54e52`), pendant le déploiement :

```
[deploy 15:11:12] Déploiement de la release 1.0.0-df54e52
error: timed out waiting for the condition                                  ← 15:16:16
[rollback 15:16:30] Retour à la release 1.0.0-6a3de9d (release écartée : 1.0.0-df54e52)
[deploy 15:16:55] Release 1.0.0-6a3de9d déployée
  OK   api : naimfer/mobility-api:1.0.0-6a3de9d, 2/2 pods prêts
  …
  OK   dernière ingestion réussie, 5012 véhicules
[rollback 15:17:42] Rollback vers 1.0.0-6a3de9d terminé et vérifié
Finished: FAILURE
```

**Cause.** Le journal de K3s montre des requêtes lentes sur sa base interne (`Slow SQL` sur SQLite/kine), puis un arrêt (`level=fatal msg="Transaction commit failed"`) à 15:13:28, et un redémarrage par systemd. Pendant environ 3 minutes, l'API Kubernetes n'a pas répondu et les rollouts n'ont pas pu aboutir. La VM manquait d'entrées/sorties disque : les images Docker de chaque build étaient entièrement reconstruites puis retéléchargées par la VM, sur le même SSD que l'hôte.

**Correction** (commit `c22df4a`) : dans les Dockerfiles, les métadonnées de build (`ARG VERSION`, `VCS_REF`, `BUILD_DATE` et le `LABEL`) sont déclarées après l'installation des dépendances. Elles invalidaient le cache Docker à chaque build. Désormais, seules les couches du code changent d'une release à l'autre : quelques centaines de Ko au lieu de plusieurs centaines de Mo à construire, pousser et tirer.

Le rollback, lui, a fonctionné dès que K3s est revenu : release précédente remise et vérifiée en 1 min 12 s.

### 6. Build #12 : un contrôle de vérification défectueux

Le build #12 a ajouté au script de vérification un contrôle de Prometheus et de Grafana. Le comptage des cibles en échec (`grep … | wc -l`) faisait échouer le script quand il n'y en avait **aucune** : avec `set -o pipefail`, le code 1 de `grep` sans résultat arrêtait le script sans message. Le pipeline a donc déclenché le rollback d'une release saine, et la vérification du rollback a échoué pour la même raison. Le service n'a pas été interrompu.

Correction : comptage tolérant l'absence de résultat, testé sur la VM avant d'être poussé (`OK Prometheus … 6 cibles collectées, aucune en échec`). C'est la limite d'un rollback automatique : il protège contre une release défectueuse, pas contre un défaut du contrôle lui-même. Le build reste rouge et le journal permet de trancher.

### 7. Builds #15 et #17 : VM saturée par des collectes simultanées

Build #15 (`1.0.0-c71d1ee`, une simple correction du dashboard Grafana) :

```
[deploy 16:29:57] Déploiement de la release 1.0.0-c71d1ee
Waiting for deployment "api" rollout to finish: 1 old replicas are pending termination...
error: timed out waiting for the condition
Échec après le début du déploiement : rollback automatique (release 1.0.0-c71d1ee écartée)
[rollback 16:35:10] Retour à la release 1.0.0-41bbe9b (release écartée : 1.0.0-c71d1ee)
[deploy 16:36:40] Release 1.0.0-41bbe9b déployée
  OK   api : naimfer/mobility-api:1.0.0-41bbe9b, 2/2 pods prêts
  OK   Cassandra : 3 nœuds UN
  …
Finished: FAILURE
```

**Cause.** Charge de la VM à 39 (4 vCPU) pendant le déploiement, qui coïncidait avec une collecte ETL planifiée : requêtes lentes de K3s sur sa base interne (`Slow SQL`), sondes en échec, et redémarrage par le kubelet des conteneurs API et des 3 nœuds Cassandra. K3s lui-même n'a pas redémarré. Le rollout de l'API n'a pas abouti dans le délai, et le pipeline est revenu à la release précédente.

Le rollback a remis le service en état et l'a vérifié (API, 3 nœuds Cassandra, collecte ETL). La même release, relancée 3 minutes plus tard sur une VM au calme (build #16), a été déployée et vérifiée sans erreur : le défaut venait de l'environnement, pas de la release.

Le build #17 (`1.0.0-454178a`) a échoué de la même façon une vingtaine de minutes plus tard, cette fois à la vérification : la collecte de contrôle s'est terminée en `partial` (des écritures Cassandra ont expiré), et le pipeline est revenu à `1.0.0-c71d1ee`.

```
  OK   collecte ETL etl-verify-1-0-0-454178a-1796399229 terminée
  ÉCHEC dernière ingestion : {"id":54,"status":"partial", …}
[rollback 16:50:19] Retour à la release 1.0.0-c71d1ee (release écartée : 1.0.0-454178a)
```

**Cause commune.** Dans les deux cas, une collecte planifiée (toutes les 5 minutes) tombait pendant le déploiement : avec le démarrage des nouveaux pods et la collecte lancée par la vérification, deux séries d'environ 5 000 écritures arrivaient en même temps sur les 3 nœuds Cassandra. Les trois JVM Cassandra et les nouveaux pods se partageaient 4 vCPU : processeur saturé à 98 %, sondes en échec, et même le kubelet signalait le nœud `NotReady` quelques secondes.

**Corrections.**
- `deploy-release.sh` suspend la collecte planifiée et attend la fin d'une collecte en cours avant d'appliquer la release ; `verify-release.sh` la réactive à sa sortie, que la vérification réussisse ou non (`trap … EXIT`), et `rollback.sh` aussi. La seule collecte pendant un déploiement est désormais celle de la vérification.
- `1.0.0-c71d1ee` restait inscrite dans `failed-releases.log` alors qu'elle tournait, vérifiée : sans correction, le rollback du build #17 l'aurait sautée. `verify-release.sh` retire maintenant de ce fichier une release qui passe la vérification (le rollback du build #17 est bien revenu à `c71d1ee`).

### Traces laissées sur la VM

Historique Kubernetes du Deployment `api`, avec le motif de chaque révision :

```
$ kubectl -n urban-mobility rollout history deployment/api
4         release 1.0.0-0dc9d40
5         rollback vers 1.0.0-79dfe3e
7         release 1.0.0-defect0
9         rollback vers 1.0.0-c7331c0
10        rollback vers 1.0.0-6a3de9d
```

Kubernetes renumérote une révision quand un pod template déjà connu revient. C'est pourquoi les numéros ne se suivent pas.

```
$ cat ~/urban-mobility/rollbacks.log
2026-12-04T13:20:34Z 1.0.0-79dfe3e (écartée : 1.0.0-0dc9d40)
2026-12-04T13:41:14Z 1.0.0-6a3de9d (écartée : 1.0.0-defect0)
2026-12-04T13:54:16Z 1.0.0-c7331c0 (écartée : 1.0.0-6a3de9d)
2026-12-04T13:57:35Z 1.0.0-6a3de9d (écartée : 1.0.0-c7331c0)
```

`failed-releases.log` a été ajouté après ces tests, quand on a vu que `1.0.0-0dc9d40` restait dans `releases.log`. Il a été initialisé à la main sur la VM avec `1.0.0-0dc9d40` et `1.0.0-defect0`.

### Bilan

| Rollback | Déclenchement | Durée (vérif. comprise) | Requêtes en échec |
|---|---|---|---|
| build #9 → `79dfe3e` | automatique, incident réel | 3 min 40 s | non mesuré |
| `defect0` → `6a3de9d` | automatique, test | 13 s | 0 / 148 |
| `6a3de9d` → `c7331c0` | manuel, Jenkins | 3 min 40 s | 5 / 100 (≈ 17 s, PostgreSQL redémarré) |
| `c7331c0` → `6a3de9d` | manuel, Jenkins | 2 min 41 s | 3 / 86 (≈ 10 s, PostgreSQL redémarré) |
| build #11 → `6a3de9d` | automatique, incident réel (K3s redémarré) | 1 min 12 s | non mesuré |
| build #12 → `6a3de9d` | automatique, bug du nouveau contrôle de supervision | 16 s (déploiement) ; vérification en échec pour la même cause | non mesuré |
| build #15 → `41bbe9b` | automatique, incident réel (VM saturée) | 1 min 30 s | non mesuré |
| build #17 → `c71d1ee` | automatique, incident réel (VM saturée, collecte `partial`) | 1 min 30 s | non mesuré |

Quand les manifests des bases ne changent pas, le rollback ne coupe pas le service. Quand ils changent, la coupure correspond au redémarrage de PostgreSQL, une seule instance : moins de 20 secondes ici.
