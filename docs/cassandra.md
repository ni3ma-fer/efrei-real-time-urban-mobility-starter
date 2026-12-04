# Cassandra : réplication RF=3 et niveaux de cohérence

Fichiers : [`k8s/base/cassandra.yaml`](../k8s/base/cassandra.yaml), [`k8s/cassandra/consistency-lab.sh`](../k8s/cassandra/consistency-lab.sh), journal complet des tests : [`preuves/cassandra-scenarios-2026-12-04.log`](preuves/cassandra-scenarios-2026-12-04.log)

## Déploiement dans Kubernetes

| Élément | Configuration |
|---|---|
| StatefulSet `cassandra` | 3 réplicas (`cassandra-0`, `-1`, `-2`), image `cassandra:4.1`, démarrage un par un (`OrderedReady`) : un nœud ne rejoint l'anneau qu'une fois le précédent prêt |
| Stockage | un volume persistant de 3 Gio **par pod** (`volumeClaimTemplates`) : un nœud redémarré retrouve ses données et son identité (Host ID) |
| Service headless `cassandra` | `clusterIP: None` : chaque pod a un nom DNS stable (`cassandra-0.cassandra.urban-mobility.svc.cluster.local`) utilisé pour la découverte (seed) et par les clients ; `publishNotReadyAddresses` pour que les nœuds se trouvent pendant leur démarrage |
| Topologie | `GossipingPropertyFileSnitch`, datacenter `datacenter1`, rack `rack1` ; seed `cassandra-0` |
| PodDisruptionBudget | `maxUnavailable: 1` : une maintenance Kubernetes (drain du nœud) n'arrête jamais deux nœuds Cassandra à la fois, donc QUORUM reste possible |
| Arrêt | `preStop: nodetool drain` : le nœud vide ses memtables et quitte l'anneau proprement |
| Ressources | heap 512 Mo, requête 1 Gio, limite 1,5 Gio par nœud (VM de 9 Go) |

Limite connue : les trois pods tournent sur la même VM. La réplication et les pannes de **nœuds Cassandra** sont réelles, mais une panne de la machine elle-même les arrêterait tous. En production, une règle d'anti-affinité placerait chaque pod sur un nœud Kubernetes différent.

## Keyspaces

Application ([`mobility/storage/cassandra.py`](../mobility/storage/cassandra.py)) et tests de cohérence :

```sql
CREATE KEYSPACE mobility
  WITH replication = {'class': 'NetworkTopologyStrategy', 'datacenter1': 3};

CREATE KEYSPACE consistency_lab
  WITH replication = {'class': 'NetworkTopologyStrategy', 'datacenter1': '3'} AND durable_writes = true;
CREATE TABLE consistency_lab.measures (id text PRIMARY KEY, value text);
```

`NetworkTopologyStrategy` place les réplicas en tenant compte du datacenter et du rack déclarés par le snitch. C'est la stratégie recommandée dès qu'il y a plusieurs nœuds. Un keyspace dédié aux tests évite de mélanger les lignes de test avec les snapshots de l'application.

## Vérification de la topologie

```
$ kubectl -n urban-mobility exec cassandra-0 -- nodetool status mobility
--  Address     Load      Tokens  Owns (effective)  Host ID                               Rack
UN  10.42.0.11  4.58 MiB  16      100.0%            41ca8165-8ff0-4fde-b333-a2214906b061  rack1
UN  10.42.0.87  4.09 MiB  16      100.0%            c0fec7e8-62db-4692-b8fa-a19f2b7a1d18  rack1
UN  10.42.0.86  4.54 MiB  16      100.0%            0dcb4ccd-1df3-4480-af3e-5d58c6ccf924  rack1

$ kubectl -n urban-mobility exec cassandra-0 -- nodetool describecluster
	Name: urban-mobility
	Snitch: org.apache.cassandra.locator.GossipingPropertyFileSnitch
	Partitioner: org.apache.cassandra.dht.Murmur3Partitioner
	Schema versions:
		6dbfc0f8-1028-3ae9-abf7-36328d815d2b: [10.42.0.86, 10.42.0.87, 10.42.0.11]
	Live: 3

$ kubectl -n urban-mobility exec cassandra-0 -- nodetool getendpoints consistency_lab measures s1-one
    10.42.0.11
    10.42.0.16
    10.42.0.14
```

- `UN` : les 3 nœuds sont *Up* et *Normal*.
- `Owns (effective) 100 %` sur chaque nœud : avec RF=3 sur 3 nœuds, chaque nœud détient une copie complète des données.
- Une seule version de schéma : les 3 nœuds sont d'accord sur la structure des tables.
- `getendpoints` : une clé donnée a bien 3 réplicas.

Les adresses IP changent quand un pod est recréé (`10.42.0.16` puis `10.42.0.85`, puis `10.42.0.87` pour `cassandra-2` pendant les tests). Le Host ID, lui, reste le même grâce au volume persistant : Cassandra reconnaît le nœud qui revient.

## Facteur de réplication et niveau de cohérence

Ce sont deux réglages différents :

- **Le facteur de réplication (RF)** est une propriété du **keyspace** : *combien de copies* de chaque donnée existent dans le cluster. RF=3 : chaque ligne est stockée sur 3 nœuds. Il est fixé à la création du keyspace et vaut pour toutes les requêtes.
- **Le niveau de cohérence (CL)** est choisi **à chaque requête** : *combien de réplicas doivent répondre* avant que le coordinateur déclare la lecture ou l'écriture réussie. Une écriture est toujours envoyée aux 3 réplicas ; le CL dit combien d'accusés de réception on attend.

| Niveau | Réponses requises avec RF=3 | Nœuds pouvant être perdus | Usage |
|---|---|---|---|
| `ONE` | 1 | 2 | disponibilité maximale, données éventuellement en retard |
| `QUORUM` | 2 (majorité : ⌊3/2⌋ + 1) | 1 | compromis : cohérence forte si lecture et écriture sont en QUORUM |
| `ALL` | 3 | 0 | cohérence maximale, la moindre panne bloque |

La règle qui garantit qu'une lecture voit la dernière écriture : **R + W > RF**, où R et W sont les nombres de réplicas attendus en lecture et en écriture. Les deux ensembles de réplicas se chevauchent alors sur au moins un nœud, qui a forcément la dernière valeur.

| Écriture \ Lecture | ONE (1) | QUORUM (2) | ALL (3) |
|---|---|---|---|
| ONE (1) | 2 ≤ 3 : **non garanti** | 3 ≤ 3 : **non garanti** | 4 > 3 : garanti |
| QUORUM (2) | 3 ≤ 3 : **non garanti** | 4 > 3 : garanti | 5 > 3 : garanti |
| ALL (3) | 4 > 3 : garanti | 5 > 3 : garanti | 6 > 3 : garanti |

L'application écrit en `LOCAL_QUORUM` et lit en `LOCAL_ONE` ([stockage.md](stockage.md#niveaux-de-cohérence-utilisés-par-lapplication)). Une écriture acquittée est donc sur au moins 2 nœuds et survit à la perte d'un nœud. La lecture privilégie la disponibilité : l'historique d'un véhicule peut avoir une collecte de retard, ce qui est acceptable pour un affichage. Le scénario 5 montre ce que coûte ce choix.

## Protocole des tests

Le script [`consistency-lab.sh`](../k8s/cassandra/consistency-lab.sh) s'exécute sur la VM et enchaîne les 5 scénarios. Pour chaque opération, il affiche la commande, le niveau de cohérence, l'état des nœuds et le résultat.

```bash
bash k8s/cassandra/consistency-lab.sh        # sur la VM ; ou un seul scénario : … 2
```

- **Requêtes** : `cqlsh` exécuté dans un pod Cassandra (`kubectl exec cassandra-N -- cqlsh -e "CONSISTENCY …; …"`). Le pod choisi est le **coordinateur** de la requête.
- **Arrêter un nœud** (scénarios 2 à 4) : `kubectl scale statefulset/cassandra --replicas=2` puis `=1`. Kubernetes arrête `cassandra-2`, puis `cassandra-1`, après un `nodetool drain`. `cassandra-0` reste toujours en service et sert de coordinateur.
- **Isoler un nœud** (scénarios 3 et 5) : `nodetool disablegossip`. Le processus tourne toujours, mais les autres nœuds le voient `DN` et ne lui envoient plus rien. Cela sert à ne laisser qu'**un seul réplica joignable**, pour lire ce qu'il contient vraiment. Sans isolement, un coordinateur ne lit pas forcément sa propre copie : une trace l'a montré, `cassandra-2` lisait les données sur `cassandra-0` et le digest sur `cassandra-1`.
- **Environnement maîtrisé** : le CronJob ETL est suspendu pendant les tests puis réactivé, et un `trap` remet le cluster en état (3 nœuds, gossip et hinted handoff actifs) même en cas d'erreur.

Exécution réelle le 04/12/2026, de 15:22:36 à 15:31:09, Cassandra 4.1.12.

## Scénario 1 : cluster sain

**État** : 3 nœuds `UN`. **Commandes** : 3 écritures depuis `cassandra-0`, une par niveau, puis les 3 lignes relues depuis `cassandra-1` à chaque niveau.

```
$ cqlsh (cassandra-0)  CONSISTENCY ONE;     INSERT INTO consistency_lab.measures (id, value) VALUES ('s1-one', 'écrit en ONE');        => OK
$ cqlsh (cassandra-0)  CONSISTENCY QUORUM;  INSERT … ('s1-quorum', 'écrit en QUORUM');                                                => OK
$ cqlsh (cassandra-0)  CONSISTENCY ALL;     INSERT … ('s1-all', 'écrit en ALL');                                                      => OK
$ cqlsh (cassandra-1)  CONSISTENCY ONE;     SELECT id, value FROM consistency_lab.measures WHERE id IN ('s1-one','s1-quorum','s1-all');
        s1-all |    écrit en ALL
        s1-one |    écrit en ONE
     s1-quorum | écrit en QUORUM
    (3 rows)                                                                                                                         => OK
  (QUORUM et ALL : mêmes 3 lignes)                                                                                                    => OK
```

| | ONE | QUORUM | ALL |
|---|---|---|---|
| Écriture | ✅ | ✅ | ✅ |
| Lecture | ✅ 3 lignes | ✅ 3 lignes | ✅ 3 lignes |

**Interprétation.** Avec tous les réplicas en ligne, les trois niveaux réussissent et renvoient les mêmes données, y compris la ligne écrite en ONE. Une écriture part toujours vers les 3 réplicas : le niveau ne change que le nombre d'accusés attendus. Les lectures passent par un autre coordinateur que les écritures, ce qui montre que les données sont répliquées et pas seulement présentes sur le nœud qui les a reçues.

## Scénario 2 : un nœud indisponible

**État** : `cassandra-2` arrêté (`kubectl scale … --replicas=2`).

```
    UN  10.42.0.11   rack1
    UN  10.42.0.14   rack1
    DN  10.42.0.16   rack1

$ cqlsh (cassandra-0)  CONSISTENCY ONE;     INSERT … ('s2-one', 'écrit en ONE, cassandra-2 arrêté');        => OK
$ cqlsh (cassandra-0)  CONSISTENCY QUORUM;  INSERT … ('s2-quorum', 'écrit en QUORUM, cassandra-2 arrêté');  => OK
$ cqlsh (cassandra-0)  CONSISTENCY ALL;     INSERT … ('s2-all', 'écrit en ALL, cassandra-2 arrêté');
    => ÉCHEC : code=1000 [Unavailable exception] message="Cannot achieve consistency level ALL" info={'consistency': 'ALL', 'required_replicas': 3, 'alive_replicas': 2}
$ cqlsh (cassandra-0)  CONSISTENCY ONE;     SELECT … WHERE id IN ('s1-one','s1-quorum','s1-all');           => OK (3 rows)
$ cqlsh (cassandra-0)  CONSISTENCY QUORUM;  SELECT …                                                         => OK (3 rows)
$ cqlsh (cassandra-0)  CONSISTENCY ALL;     SELECT …
    => ÉCHEC : … "Cannot achieve consistency level ALL" … 'required_replicas': 3, 'alive_replicas': 2
```

| | ONE | QUORUM | ALL |
|---|---|---|---|
| Écriture | ✅ | ✅ | ❌ `Unavailable` (2 vivants sur 3 requis) |
| Lecture | ✅ | ✅ | ❌ `Unavailable` |

**Interprétation.** ONE (1 réplica) et QUORUM (2 réplicas) restent possibles avec 2 nœuds sur 3. ALL exige les 3 : le coordinateur refuse **avant** d'exécuter quoi que ce soit (`Unavailable`, pas `Timeout`), puisqu'il sait par le gossip qu'un réplica est hors service. L'écriture `s2-all` n'a donc été appliquée nulle part. Les écritures réussies `s2-one` et `s2-quorum` sont conservées par le coordinateur sous forme de **hints**, pour `cassandra-2`.

L'application continue de fonctionner dans ce cas : l'ETL écrit en `LOCAL_QUORUM` et l'API lit en `LOCAL_ONE`.

![Grafana pendant le scénario 2](images/grafana-cassandra-1-noeud-arrete.jpg)

*Supervision pendant le scénario 2 : « Nœuds Cassandra prêts » à 2 (orange : QUORUM encore possible), et le driver de l'API voit `10.42.0.16` (cassandra-2) en KO.*

## Scénario 3 : retour du nœud

**État** : `cassandra-2` redémarré (`--replicas=3`) ; les 3 nœuds repassent `UN`. Le pod a une nouvelle IP (`10.42.0.85`) mais le même volume et le même Host ID.

**Vérification de la convergence.** Pour prouver que `cassandra-2` a reçu les écritures faites pendant son absence, on isole `cassandra-0` et `cassandra-1` : `cassandra-2` devient le seul réplica joignable, et une lecture ONE ne peut lire que sa copie.

```
$ kubectl exec cassandra-0 -- nodetool disablegossip
$ kubectl exec cassandra-1 -- nodetool disablegossip
État des nœuds (vu de cassandra-2) :
    UN  10.42.0.85   rack1
    DN  10.42.0.11   rack1
    DN  10.42.0.14   rack1
$ cqlsh (cassandra-2)  CONSISTENCY ONE; TRACING ON;  SELECT id, value FROM consistency_lab.measures WHERE id IN ('s2-one','s2-quorum');
        s2-one |    écrit en ONE, cassandra-2 arrêté
     s2-quorum | écrit en QUORUM, cassandra-2 arrêté
    (2 rows)
    trace : 10.42.0.85 : Read 1 live rows and 0 tombstone cells   (× 2)

$ (gossip rétabli)
$ cqlsh (cassandra-2)  CONSISTENCY ALL;  SELECT … WHERE id IN ('s1-one','s1-quorum','s1-all','s2-one','s2-quorum');
    (5 rows)                                                                                    => OK
```

**Interprétation.** La trace confirme que seule la copie de `cassandra-2` (`10.42.0.85`) a été lue. Elle contient les deux lignes écrites pendant son arrêt : les **hints** stockés par `cassandra-0` lui ont été rejoués à son retour (hinted handoff, fenêtre de 3 h dans `cassandra.yaml`). Aucune lecture de ces clés n'avait eu lieu entre-temps, donc ce n'est pas un read repair. La lecture ALL réussit à nouveau : les 3 réplicas répondent et leurs données concordent.

`nodetool listpendinghints` n'a affiché aucun hint en attente, ni pendant l'arrêt ni après. La commande ne liste que les hints déjà écrits dans les fichiers de hints, et les nôtres ont été livrés avant. La preuve de livraison est la lecture isolée ci-dessus.

## Scénario 4 : deux nœuds indisponibles

**État** : `cassandra-1` et `cassandra-2` arrêtés (`--replicas=1`). Un seul réplica reste accessible.

```
$ cqlsh (cassandra-0)  CONSISTENCY ONE;     INSERT … ('s4-one', 'écrit en ONE, un seul nœud');   => OK
$ cqlsh (cassandra-0)  CONSISTENCY QUORUM;  INSERT … ('s4-quorum', …);
    => ÉCHEC : code=1000 [Unavailable exception] message="Cannot achieve consistency level QUORUM" info={'consistency': 'QUORUM', 'required_replicas': 2, 'alive_replicas': 1}
$ cqlsh (cassandra-0)  CONSISTENCY ALL;     INSERT … ('s4-all', …);
    => ÉCHEC : … "Cannot achieve consistency level ALL" … 'required_replicas': 3, 'alive_replicas': 1
$ cqlsh (cassandra-0)  CONSISTENCY ONE;     SELECT … WHERE id IN ('s1-one','s4-one');            => OK (2 rows)
$ cqlsh (cassandra-0)  CONSISTENCY QUORUM;  SELECT …   => ÉCHEC : … QUORUM … 'required_replicas': 2, 'alive_replicas': 1
$ cqlsh (cassandra-0)  CONSISTENCY ALL;     SELECT …   => ÉCHEC : … ALL … 'required_replicas': 3, 'alive_replicas': 1

(retour des deux nœuds, puis)
$ cqlsh (cassandra-1)  CONSISTENCY ALL;  SELECT id, value FROM consistency_lab.measures WHERE id = 's4-one';   => OK (1 row)
```

| | ONE | QUORUM | ALL |
|---|---|---|---|
| Écriture | ✅ | ❌ `Unavailable` (1 vivant sur 2 requis) | ❌ `Unavailable` (1 sur 3) |
| Lecture | ✅ | ❌ | ❌ |

**Interprétation.** Avec un seul réplica, seul ONE fonctionne. C'est la limite de disponibilité de QUORUM : il tolère la perte d'**un** nœud sur trois, pas de deux. Pour l'application, les écritures de l'ETL (`LOCAL_QUORUM`) échoueraient : l'exécution passerait en `partial`, avec PostgreSQL à jour et l'historique Cassandra manquant pour ce cycle. La lecture de l'API (`LOCAL_ONE`) continuerait. La ligne `s4-one`, écrite sur un seul nœud, est ensuite lue en ALL sur un autre coordinateur : les hints l'ont propagée aux deux nœuds revenus.

![Grafana pendant le scénario 4](images/grafana-cassandra-2-noeuds-arretes.jpg)

*Supervision pendant le scénario 4 : « Nœuds Cassandra prêts » à 1 (rouge : seul ONE reste possible), une alerte active et un pod non prêt.*

## Scénario 5 : cohérence, lecture après écriture selon le niveau

**Objectif.** Montrer qu'une écriture acquittée n'est pas forcément visible par toutes les lectures, et ce que changent les niveaux. Pour observer une vraie divergence entre réplicas, le hinted handoff est désactivé pendant ce scénario (`nodetool disablehandoff` sur les 3 nœuds). Sinon, le nœud en retard serait rattrapé dès son retour, comme au scénario 3.

**Déroulé et résultats :**

```
1. v1 écrite en ALL : les 3 réplicas ont v1
$ cqlsh (cassandra-0)  CONSISTENCY ALL;  INSERT INTO consistency_lab.measures (id, value) VALUES ('s5', 'v1');    => OK

2. cassandra-2 isolé, v2 écrite en ONE
$ kubectl exec cassandra-2 -- nodetool disablegossip        (vu de cassandra-0 : DN 10.42.0.87)
$ cqlsh (cassandra-0)  CONSISTENCY ONE;  INSERT … VALUES ('s5', 'v2');                                            => OK
$ cqlsh (cassandra-0)  CONSISTENCY QUORUM;  SELECT id, value, writetime(value) … WHERE id = 's5';
     s5 |    v2 | 1796394587503704
$ kubectl exec cassandra-2 -- nodetool enablegossip         (cassandra-2 revient, sans hint : il n'a que v1)

3. Lecture ONE avec cassandra-2 comme seul réplica joignable
$ kubectl exec cassandra-0 -- nodetool disablegossip ; kubectl exec cassandra-1 -- nodetool disablegossip
$ cqlsh (cassandra-2)  CONSISTENCY ONE; TRACING ON;  SELECT id, value, writetime(value) … WHERE id = 's5';
     s5 |    v1 | 1796394579747989                      ← valeur périmée
    trace : 10.42.0.87 : Read 1 live rows and 0 tombstone cells
$ cqlsh (cassandra-2)  CONSISTENCY QUORUM;  SELECT …
    => ÉCHEC : … "Cannot achieve consistency level QUORUM" … 'required_replicas': 2, 'alive_replicas': 1

4. Cluster complet, lectures depuis le même coordinateur cassandra-2
$ cqlsh (cassandra-2)  CONSISTENCY QUORUM; TRACING ON;  SELECT …
     s5 |    v2 | 1796394587503704
    trace : reading data from /10.42.0.11 ; reading digest from /10.42.0.86   (les deux ont v2)
$ cqlsh (cassandra-2)  CONSISTENCY ALL; TRACING ON;  SELECT …
     s5 |    v2 | 1796394587503704
    trace : reading digest from /10.42.0.11 ; reading digest from /10.42.0.86
            Digest mismatch: Mismatch for key DecoratedKey(407517174468501100, 7335)
            Sending read-repair-mutation to Full(/10.42.0.87:7000, …)

5. cassandra-2 de nouveau seul joignable, après la lecture ALL
$ cqlsh (cassandra-2)  CONSISTENCY ONE;  SELECT …
     s5 |    v2 | 1796394587503704                      ← réplica réparé
```

| Étape | Lecture | Résultat | Pourquoi |
|---|---|---|---|
| 3 | ONE, seul `cassandra-2` joignable | **v1** (périmée) | W=1 + R=1 = 2 ≤ 3 : rien ne garantit que le réplica lu a reçu l'écriture ; ici il ne l'a pas reçue |
| 3 | QUORUM, seul `cassandra-2` joignable | ❌ `Unavailable` | QUORUM préfère échouer plutôt que renvoyer une valeur dont il ne peut pas garantir la fraîcheur |
| 4 | QUORUM, 3 nœuds | **v2** | les 2 réplicas interrogés (`-0`, `-1`) avaient v2. Avec W=1, c'est la chance du choix des réplicas qui donne v2, pas une garantie (W+R = 3 ≤ 3) |
| 4 | ALL, 3 nœuds | **v2** + read repair | les 3 réplicas répondent ; le digest de `cassandra-2` diffère, le coordinateur garde la valeur au **timestamp le plus récent** (`…587503704` > `…579747989`, *last write wins*) et réécrit v2 sur `cassandra-2` |
| 5 | ONE, seul `cassandra-2` joignable | **v2** | le read repair de l'étape 4 a fait converger le réplica |

**Interprétation.**

- Un niveau de cohérence faible en écriture et en lecture (ONE/ONE) donne de la disponibilité au prix de **lectures périmées** : la lecture de l'étape 3 a réussi, mais avec l'ancienne valeur.
- La garantie vient du chevauchement R + W > RF. QUORUM/QUORUM (2 + 2 > 3) ou ONE en écriture et ALL en lecture (1 + 3 > 3) assurent de lire la dernière valeur acquittée. ONE/QUORUM (1 + 2 = 3) ne le garantit pas : l'étape 4 a lu v2 parce que les deux réplicas choisis l'avaient.
- Les mécanismes de convergence (hinted handoff au scénario 3, read repair ici, et `nodetool repair` planifié en production) rattrapent les réplicas en retard, mais **après coup**. Entre-temps, seul le niveau de cohérence protège la lecture.
- Cassandra départage deux versions par le **timestamp d'écriture**, pas par l'ordre logique de l'application. Comme le rappelle le cahier des charges, un niveau de cohérence ne remplace pas une stratégie applicative de gestion des conflits. Deux écritures concurrentes sur la même clé laissent gagner la plus récente selon les horloges, sans fusion.

## Synthèse

| Scénario | Nœuds en ligne | ONE | QUORUM | ALL |
|---|---|---|---|---|
| 1. Cluster sain | 3 | ✅ | ✅ | ✅ |
| 2. Un nœud arrêté | 2 | ✅ | ✅ | ❌ Unavailable |
| 3. Retour du nœud | 3 | ✅ (données rattrapées par hints) | ✅ | ✅ |
| 4. Deux nœuds arrêtés | 1 | ✅ | ❌ Unavailable | ❌ Unavailable |
| 5. Cohérence | 3, un réplica en retard | ✅ mais **v1 périmée** sur le réplica en retard | ✅ v2 (non garanti avec W=ONE) | ✅ v2 + read repair |

Avec RF=3 et un nœud en panne, l'application garde des écritures sûres en QUORUM et des lectures disponibles. Avec deux nœuds en panne, seules les opérations en ONE passent.
