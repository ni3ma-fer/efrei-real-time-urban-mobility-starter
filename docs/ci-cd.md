# Chaîne CI/CD : Jenkins et SonarQube

Fichiers : [`Jenkinsfile`](../Jenkinsfile) · [`sonar-project.properties`](../sonar-project.properties) · [`ci/`](../ci)

Jenkins et SonarQube tournent dans Docker sur le poste de développement ([`ci/docker-compose.yml`](../ci/docker-compose.yml)). Jenkins construit les images avec le Docker de l'hôte, les publie sur Docker Hub, puis déploie par SSH sur la VM K3s.

```mermaid
flowchart LR
  dev[git push dev] --> gh[(GitHub)]
  gh -- scrutation 2 min --> J[Jenkins]
  J -- analyse --> S[SonarQube]
  S -- webhook Quality Gate --> J
  J -- docker push --> DH[(Docker Hub)]
  J -- SSH + kubectl --> K[VM K3s]
  K -- docker pull --> DH
```

## Installation

Prérequis : Docker Desktop, Python 3.

```bash
python ci/bootstrap.py
```

Le script est idempotent. Il :

1. crée `ci/.env` depuis `ci/.env.example` et génère les mots de passe (Jenkins, SonarQube, base SonarQube) ;
2. démarre SonarQube et sa base PostgreSQL ;
3. configure SonarQube par son API : mot de passe admin, projet `urban-mobility`, Quality Gate, webhook vers Jenkins, token d'analyse limité au projet (écrit dans `ci/.env`). SonarQube refuse par défaut les webhooks vers des adresses privées ; seul le sous-réseau Docker de la CI (où tourne Jenkins) est autorisé (`sonar.validateWebhooks.allowedAddresses`) ;
4. construit l'image Jenkins et la démarre.

| Service | URL | Identifiants |
|---|---|---|
| Jenkins | http://localhost:8080 | `admin`, mot de passe `JENKINS_ADMIN_PASSWORD` de `ci/.env` |
| SonarQube | http://localhost:9000 | `admin`, mot de passe `SONAR_ADMIN_PASSWORD` de `ci/.env` |

`ci/.env` est ignoré par Git. Aucun secret n'apparaît dans le dépôt, les images ou les journaux de build.

### Credentials à saisir dans Jenkins

Jenkins › Administrer Jenkins › Credentials › System › Global credentials › Add Credentials :

| ID | Type | Contenu | Utilisé par |
|---|---|---|---|
| `dockerhub` | Username with password | utilisateur `naimfer`, mot de passe = token d'accès Docker Hub (Account settings › Personal access tokens, droits *Read & Write*) | Publication Docker Hub |
| `k8s-vm-ssh` | SSH Username with private key | créé automatiquement au démarrage depuis `ci/secrets/k8s_deploy_ed25519` (utilisateur `ubuntu`) | Déploiement, Vérification, rollback |
| `sonar-token` | Secret text | créé automatiquement au démarrage depuis `SONAR_TOKEN` | Analyse SonarQube |

Le token Docker Hub est saisi uniquement dans Jenkins, la clé SSH reste dans `ci/secrets/` (ignoré par Git) ; Jenkins les masque dans les journaux.

## Image Jenkins

[`ci/jenkins/Dockerfile`](../ci/jenkins/Dockerfile) part de `jenkins/jenkins:2.580.3-lts-jdk21` et ajoute :

- Python 3.13 (Debian 13), pour la préparation et les tests ;
- le client Docker et buildx, qui pilotent le Docker de l'hôte par `/var/run/docker.sock` (l'utilisateur `jenkins` est ajouté au groupe 0, propriétaire du socket) ;
- `sonar-scanner` 8.5 ;
- le client SSH pour le déploiement.

La configuration est entièrement déclarative :

| Fichier | Contenu |
|---|---|
| [`plugins.txt`](../ci/jenkins/plugins.txt) | plugins installés à la construction de l'image (JCasC, Job DSL, Pipeline, Git, SonarQube, JUnit, Coverage, SSH Agent…) |
| [`casc.yaml`](../ci/jenkins/casc.yaml) | sécurité (compte admin, pas d'inscription, pas d'accès anonyme), serveur SonarQube, variables globales, création du job `urban-mobility` |
| [`init.groovy.d/10-sonar-credential.groovy`](../ci/jenkins/init.groovy.d/10-sonar-credential.groovy) | crée ou met à jour le credential `sonar-token` |

Le credential SonarQube est créé par script plutôt que par JCasC : un bloc `credentials` JCasC remplace toute la liste à chaque rechargement et effacerait les credentials saisis à la main (Docker Hub, SSH).

## Déclenchement

Le job `urban-mobility` lit le `Jenkinsfile` de la branche `dev` et scrute le dépôt toutes les 2 minutes (`pollSCM('H/2 * * * *')`). Un webhook GitHub n'est pas possible : Jenkins tourne en local et n'est pas joignable depuis Internet. Un build peut aussi être lancé à la main (« Lancer un build »).

## Étapes du pipeline

| Étape | Ce qui est fait | Échec si |
|---|---|---|
| Checkout | récupération du commit ; calcul du tag `<version>-<commit court>` (ex. `1.0.0-66b7d6d`), version lue dans `mobility/__init__.py` | dépôt inaccessible |
| Préparation | environnement virtuel Python, dépendances `requirements/dev.txt` | dépendance introuvable |
| Tests | `pytest` avec couverture ; rapports JUnit et Cobertura publiés dans Jenkins | un test échoue ou couverture < 80 % (`fail_under` de `.coveragerc`) |
| Analyse SonarQube | `sonar-scanner` envoie le code, la couverture et les résultats de tests | analyse refusée |
| Quality Gate | attend le verdict de SonarQube (webhook) | Quality Gate rouge : le pipeline s'arrête, rien n'est publié |
| Build Docker | 3 images (`api`, `etl`, `dashboard`) avec labels OCI (version, commit, date) | erreur de construction |
| Publication Docker Hub | `docker push` des tags `<version>-<commit>` et `latest`, puis `docker logout` | token invalide, réseau |
| Déploiement K3s | copie des manifests du commit sur la VM, `kubectl apply -k` avec le tag du build, attente des rollouts (voir [kubernetes.md](kubernetes.md#déploiement)) | un rollout ne se termine pas dans le délai |
| Vérification | images de la release, pods prêts, 3 nœuds Cassandra UN, collecte ETL de bout en bout, santé de l'API, dashboard ([détail](kubernetes.md#vérification)) | un contrôle échoue |

Le déploiement et la vérification s'exécutent si `K8S_DEPLOY_ENABLED=true` dans `ci/.env` (activé). Avec `false`, le pipeline s'arrête proprement après la publication.

Après chaque build, les images taguées du build sont supprimées du Docker local (les couches restent en cache) et l'espace de travail est nettoyé.

### Tags des images

| Tag | Usage |
|---|---|
| `naimfer/mobility-<composant>:1.0.0-66b7d6d` | immuable, déployé sur Kubernetes ; permet de savoir quel commit tourne et de revenir à une version précise (rollback) |
| `naimfer/mobility-<composant>:latest` | dernière version publiée, pour un essai rapide ; jamais utilisé par les manifests Kubernetes |

## SonarQube

Version Community 26.12, avec sa propre base PostgreSQL ([`ci/docker-compose.yml`](../ci/docker-compose.yml)).

Périmètre d'analyse ([`sonar-project.properties`](../sonar-project.properties)) :

- sources : `mobility/`, `starter/`, `frontend/` ; tests : `tests/` ;
- couverture lue dans `reports/coverage.xml` (produit par l'étape Tests) ;
- exclusions de couverture identiques à `.coveragerc` (`starter/main.py`, `frontend/app.py`, justifiées dans [tests-qualite.md](tests-qualite.md#périmètre-de-couverture)) ;
- les tests sont exclus du calcul de duplication.

### Quality Gate « Urban Mobility »

Défini par [`ci/bootstrap.py`](../ci/bootstrap.py) et appliqué par défaut au projet. Une seule condition non remplie bloque le pipeline.

| Métrique | Condition d'échec |
|---|---|
| Couverture (code global) | < 80 % |
| Lignes dupliquées (code global) | > 3 % |
| Couverture du nouveau code | < 80 % |
| Lignes dupliquées du nouveau code | > 3 % |
| Note de fiabilité (bugs) | moins bonne que A |
| Note de sécurité (vulnérabilités) | moins bonne que A |

Les conditions portent aussi sur le code global : la version Community n'analyse qu'une branche, et le premier build n'a pas de « nouveau code ».

## Résultats (04/12/2026)

Build #4, commit `3a186d1` : **SUCCESS** en 6 min (dont 4 min de build Docker).

| Mesure SonarQube | Valeur | Seuil |
|---|---|---|
| Couverture | 98,5 % | ≥ 80 % |
| Lignes dupliquées | 0,0 % | ≤ 3 % |
| Bugs / vulnérabilités / code smells | 0 / 0 / 0 | note A |
| Tests | 205 | |
| Lignes de code | 2 712 | |

Images publiées : `naimfer/mobility-api`, `naimfer/mobility-etl`, `naimfer/mobility-dashboard`, tags `1.0.0-3a186d1` et `latest`.

### Durée du pipeline après correction du cache Docker

Build #13, commit `11538b6` : **SUCCESS en 2 min 40 s**, du checkout à la vérification (supervision comprise), contre 15 à 18 min pour les builds #9 à #11.

| Étape | Durée |
|---|---|
| Préparation (venv, cache pip) | 42 s |
| Tests + couverture | 12 s |
| Analyse SonarQube + Quality Gate | 24 s |
| Build Docker (3 images) | **7 s** (couches de dépendances en cache) |
| Publication Docker Hub | 27 s |
| Déploiement K3s (application + supervision) | 22 s |
| Vérification (10 contrôles, dont une collecte ETL réelle) | 18 s |

Avant la correction, les `ARG` de version déclarés avant `pip install` invalidaient le cache : chaque build réinstallait toutes les dépendances, et la VM retéléchargeait des couches de plusieurs centaines de Mo (cause de l'incident K3s du build #11, voir [rollback.md](rollback.md#5-second-incident-réel--k3s-redémarré-pendant-le-build-11)).

### Premier pipeline complet jusqu'au cluster

Build #7, commit `c7331c0`, déclenché automatiquement par la scrutation du dépôt : **SUCCESS** en 9 min 28 s, les 9 étapes en vert.

| Étape | Durée |
|---|---|
| Checkout + Préparation + Tests | 56 s |
| Analyse SonarQube + Quality Gate (OK) | 23 s |
| Build Docker (3 images) | 3 min 25 s |
| Publication Docker Hub | 44 s |
| Déploiement K3s (mise à jour progressive) | 3 min 28 s |
| Vérification | 18 s |

```
  OK   api : naimfer/mobility-api:1.0.0-c7331c0, 2/2 pods prêts
  OK   dashboard : naimfer/mobility-dashboard:1.0.0-c7331c0, 1/1 pods prêts
  OK   CronJob etl : naimfer/mobility-etl:1.0.0-c7331c0
  OK   Cassandra : 3 nœuds UN
  OK   collecte ETL etl-verify-1-0-0-c7331c0-1796387841 terminée
  OK   API http://127.0.0.1:30080/api/health : {"status":"ok","version":"1.0.0","postgres":"ok","cassandra":"ok",...}
  OK   dernière ingestion réussie, 4899 véhicules
  OK   dashboard http://127.0.0.1:30501
Release 1.0.0-c7331c0 vérifiée.
```

### Le Quality Gate bloque réellement

À la première analyse (build #3), SonarQube a relevé 9 défauts de fiabilité : des tests de NaN écrits `x != x` (règle `python:S1764`) et une fermeture de ressource après `yield` non protégée (`python:S9152`). Note de fiabilité C, Quality Gate **ERROR** : le pipeline s'est arrêté avant le build Docker, rien n'a été publié. Les défauts ont été corrigés (commit `3a186d1` : `rules.is_missing`, `try/finally`), et le build suivant est passé.

### Incidents de mise en place

| Symptôme | Cause | Correction |
|---|---|---|
| Rapport de couverture refusé par Jenkins (« duplicate element ») | trois racines de mesure : le paquet `api` apparaissait deux fois (`mobility/api`, `starter/api`) | couverture mesurée depuis la racine (`source = .`, `relative_files`) |
| Étape Quality Gate bloquée en attente | SonarQube refuse les webhooks vers des adresses privées | sous-réseau Docker de la CI autorisé (`sonar.validateWebhooks.allowedAddresses`) |
| Préparation en 3 min 30 | dépendances retéléchargées à chaque build | cache pip dans le volume Jenkins (40 s) |
| Job `urban-mobility-rollback` absent de l'interface après redémarrage | `config.xml` écrit par Job DSL mais job non chargé en mémoire | rechargement de la configuration (`Manage Jenkins → Reload Configuration from Disk`, ou `POST /reload`) |
| Build #12 rouge, rollback automatique d'une release saine | contrôle Prometheus du script de vérification : `grep` sans résultat (aucune cible en panne) + `pipefail` = arrêt silencieux | comptage tolérant l'absence de résultat ([rollback.md](rollback.md#6-build-12--un-contrôle-de-vérification-défectueux)) |
| Build #9 rouge, rollback automatique déclenché | VM saturée pendant le déploiement : sondes PostgreSQL expirées (1 s), PostgreSQL redémarré, ETL de vérification hors délai | délais des sondes portés à 5–10 s (commit `6a3de9d`) ; détail dans [rollback.md](rollback.md#1-incident-réel--rollback-automatique-au-build-9) |

## Rollback

Un échec du déploiement ou de la vérification déclenche un rollback automatique vers la dernière release saine (bloc `post { failure }`). Le job `urban-mobility-rollback` permet un retour manuel vers n'importe quelle release. Procédures et tests réels : [rollback.md](rollback.md).

## Exploitation

```bash
docker compose -f ci/docker-compose.yml --env-file ci/.env ps        # état
docker compose -f ci/docker-compose.yml --env-file ci/.env logs -f jenkins
docker compose -f ci/docker-compose.yml --env-file ci/.env stop      # arrêt (données conservées)
```

Les données (jobs, historique des builds, analyses SonarQube) sont dans des volumes Docker nommés et survivent aux redémarrages.
