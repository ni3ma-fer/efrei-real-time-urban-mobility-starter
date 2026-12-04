#!/usr/bin/env bash
# Scénarios de réplication et de cohérence Cassandra (cahier des charges §5.8).
# S'exécute SUR LA VM (kubectl), cluster en service. Résultats commentés : docs/cassandra.md
#
#   bash consistency-lab.sh            # les 5 scénarios
#   bash consistency-lab.sh 2          # un seul scénario (le 3 suppose le 2, le 5 est autonome)
#
# Deux façons de rendre un nœud indisponible :
#  - arrêt : réduction du StatefulSet (kubectl scale). Kubernetes arrête d'abord cassandra-2,
#    puis cassandra-1 ; cassandra-0 reste le coordinateur. Les volumes persistants sont
#    conservés : au retour, chaque nœud retrouve ses données et son identité ;
#  - isolement : nodetool disablegossip. Le nœud tourne mais les autres le voient DN et ne
#    lui envoient plus rien. Sert à ne laisser qu'UN réplica joignable, pour lire ce que
#    contient vraiment ce réplica (un coordinateur ne lit pas forcément sa propre copie).
# Le CronJob ETL est suspendu pendant les tests puis réactivé.
set -uo pipefail

NS=urban-mobility
KS=consistency_lab
T="$KS.measures"
SCENARIOS="${1:-1 2 3 4 5}"

k() { kubectl -n "$NS" "$@"; }
title() { printf '\n==================== %s ====================\n' "$*"; }
step() { printf '\n--- %s\n' "$*"; }

# cql <pod coordinateur> <niveau> <requête> : affiche la commande et son résultat.
cql() {
  local pod=$1 cl=$2 q=$3 out
  printf '$ cqlsh (%s)  CONSISTENCY %s;  %s\n' "$pod" "$cl" "$q"
  out=$(k exec "$pod" -- cqlsh -e "CONSISTENCY $cl; $q" 2>&1 | grep -v -e '^Consistency level set' -e '^ *$')
  if grep -qiE 'error|exception|unavailable|timeout' <<<"$out"; then
    # Message du serveur seul (le reste est l'enveloppe du driver Python).
    echo "    => ÉCHEC : $(grep -oE 'code=[0-9]+ \[[^]]+\] message=.*' <<<"$out" | head -1 | tr -d '\\' | sed "s/')})*\$//")"
  else
    sed 's/^/    /' <<<"$out"
    echo "    => OK"
  fi
}

# Lecture tracée : montre quel(s) nœud(s) ont réellement répondu.
cql_traced() {
  local pod=$1 cl=$2 q=$3 out
  printf '$ cqlsh (%s)  CONSISTENCY %s; TRACING ON;  %s\n' "$pod" "$cl" "$q"
  out=$(k exec "$pod" -- cqlsh -e "CONSISTENCY $cl; TRACING ON; $q" 2>&1)
  sed -n '/^ *id *|/,/^([0-9]* rows)/p' <<<"$out" | sed 's/^/    /'
  echo "    trace (lectures de données) :"
  grep -E 'Read [0-9]+ live rows|reading (data|digest) from|Sending READ|Digest mismatch|repair' <<<"$out" \
    | awk -F'|' '{gsub(/^ +| +$/,"",$1); gsub(/^ +| +$/,"",$3); print "      " $3 " : " $1}' | sort -u
}

nodes() {
  local from=${1:-cassandra-0}
  echo "État des nœuds (nodetool status, vu de $from) :"
  k exec "$from" -- nodetool status 2>/dev/null | grep -E '^(UN|DN|UJ|UL|DL)' \
    | awk '{printf "    %s  %-12s %s\n", $1, $2, $NF}'
  k get pods -l app.kubernetes.io/name=cassandra --no-headers -o custom-columns=POD:.metadata.name,IP:.status.podIP,ETAT:.status.phase | sed 's/^/    /'
}

hints() {
  echo "Hints en attente sur cassandra-0 (nodetool listpendinghints) :"
  k exec cassandra-0 -- nodetool listpendinghints 2>&1 | sed 's/^/    /'
}

# scale <n> : n nœuds Cassandra en service, attend l'état stable correspondant.
scale() {
  local n=$1
  echo "\$ kubectl -n $NS scale statefulset/cassandra --replicas=$n"
  k scale statefulset/cassandra --replicas="$n" >/dev/null
  if [[ $n -lt 3 ]]; then
    for i in $(seq "$n" 2); do k wait --for=delete "pod/cassandra-$i" --timeout=300s >/dev/null 2>&1 || true; done
    until [[ $(k exec cassandra-0 -- nodetool status 2>/dev/null | grep -c '^DN') -eq $((3 - n)) ]]; do sleep 5; done
  else
    k rollout status statefulset/cassandra --timeout=900s >/dev/null
    until [[ $(k exec cassandra-0 -- nodetool status 2>/dev/null | grep -c '^UN') -eq 3 ]]; do sleep 5; done
  fi
}

# isolate <observateur> <pods…> : coupe le gossip des pods, attend que l'observateur les voie DN.
isolate() {
  local from=$1; shift
  for p in "$@"; do echo "\$ kubectl exec $p -- nodetool disablegossip"; k exec "$p" -- nodetool disablegossip; done
  until [[ $(k exec "$from" -- nodetool status 2>/dev/null | grep -c '^DN') -eq $# ]]; do sleep 3; done
}
# rejoin <pods…> : rétablit le gossip, attend 3 nœuds UN vus de chaque nœud.
rejoin() {
  for p in "$@"; do echo "\$ kubectl exec $p -- nodetool enablegossip"; k exec "$p" -- nodetool enablegossip; done
  for i in 0 1 2; do
    until [[ $(k exec "cassandra-$i" -- nodetool status 2>/dev/null | grep -c '^UN') -eq 3 ]]; do sleep 3; done
  done
}

wait_hints_delivered() {
  for _ in $(seq 1 36); do
    k exec cassandra-0 -- nodetool listpendinghints 2>/dev/null | grep -q 'This node does not have any pending hints' && return 0
    sleep 5
  done
  echo "    (hints toujours en attente après 3 min)"
}

restore() {
  step "Remise en état : 3 nœuds, hinted handoff actif, CronJob ETL réactivé"
  k scale statefulset/cassandra --replicas=3 >/dev/null
  k rollout status statefulset/cassandra --timeout=900s >/dev/null
  for i in 0 1 2; do
    k exec "cassandra-$i" -- nodetool enablegossip >/dev/null 2>&1 || true
    k exec "cassandra-$i" -- nodetool enablehandoff >/dev/null 2>&1 || true
  done
  k patch cronjob etl -p '{"spec":{"suspend":false}}' >/dev/null
  nodes
}
trap restore EXIT

title "Préparation"
echo "Début : $(date '+%d/%m/%Y %H:%M:%S')"
k patch cronjob etl -p '{"spec":{"suspend":true}}' >/dev/null
echo "CronJob ETL suspendu pendant les tests (environnement maîtrisé)."
k exec cassandra-0 -- cqlsh -e "
  CREATE KEYSPACE IF NOT EXISTS $KS
    WITH replication = {'class': 'NetworkTopologyStrategy', 'datacenter1': 3};
  CREATE TABLE IF NOT EXISTS $T (id text PRIMARY KEY, value text);
  CONSISTENCY ALL;
  TRUNCATE $T;"
k exec cassandra-0 -- cqlsh -e "DESCRIBE KEYSPACE $KS" | grep -E 'CREATE (KEYSPACE|TABLE)' -A1 | sed 's/^/    /'
nodes
echo "Répartition des réplicas de la clé 's1-one' (nodetool getendpoints) :"
k exec cassandra-0 -- nodetool getendpoints "$KS" measures s1-one | sed 's/^/    /'

for s in $SCENARIOS; do case $s in
1)
  title "Scénario 1 — cluster sain"
  nodes
  step "Écritures (coordinateur cassandra-0)"
  for cl in ONE QUORUM ALL; do
    cql cassandra-0 "$cl" "INSERT INTO $T (id, value) VALUES ('s1-${cl,,}', 'écrit en $cl');"
  done
  step "Lectures (coordinateur cassandra-1, autre nœud que l'écriture)"
  for cl in ONE QUORUM ALL; do
    cql cassandra-1 "$cl" "SELECT id, value FROM $T WHERE id IN ('s1-one','s1-quorum','s1-all');"
  done
  ;;
2)
  title "Scénario 2 — un nœud indisponible (cassandra-2 arrêté)"
  scale 2
  nodes
  hints
  step "Écritures (coordinateur cassandra-0)"
  for cl in ONE QUORUM ALL; do
    cql cassandra-0 "$cl" "INSERT INTO $T (id, value) VALUES ('s2-${cl,,}', 'écrit en $cl, cassandra-2 arrêté');"
  done
  step "Lectures des données du scénario 1"
  for cl in ONE QUORUM ALL; do
    cql cassandra-0 "$cl" "SELECT id, value FROM $T WHERE id IN ('s1-one','s1-quorum','s1-all');"
  done
  hints
  ;;
3)
  title "Scénario 3 — retour du nœud cassandra-2"
  scale 3
  nodes
  step "Livraison des hints stockés pendant l'arrêt"
  wait_hints_delivered
  hints
  step "Contenu du réplica cassandra-2 seul : cassandra-0 et cassandra-1 isolés"
  isolate cassandra-2 cassandra-0 cassandra-1
  nodes cassandra-2
  cql_traced cassandra-2 ONE "SELECT id, value FROM $T WHERE id IN ('s2-one','s2-quorum');"
  rejoin cassandra-0 cassandra-1
  step "Lecture ALL : les 3 réplicas répondent et concordent"
  nodes
  cql cassandra-2 ALL "SELECT id, value FROM $T WHERE id IN ('s1-one','s1-quorum','s1-all','s2-one','s2-quorum');"
  ;;
4)
  title "Scénario 4 — deux nœuds indisponibles (cassandra-1 et cassandra-2 arrêtés)"
  scale 1
  nodes
  step "Écritures (coordinateur cassandra-0, seul réplica accessible)"
  for cl in ONE QUORUM ALL; do
    cql cassandra-0 "$cl" "INSERT INTO $T (id, value) VALUES ('s4-${cl,,}', 'écrit en $cl, un seul nœud');"
  done
  step "Lectures"
  for cl in ONE QUORUM ALL; do
    cql cassandra-0 "$cl" "SELECT id, value FROM $T WHERE id IN ('s1-one','s4-one');"
  done
  hints
  step "Retour des deux nœuds"
  scale 3
  nodes
  wait_hints_delivered
  cql cassandra-1 ALL "SELECT id, value FROM $T WHERE id = 's4-one';"
  ;;
5)
  title "Scénario 5 — cohérence : lecture après écriture selon le niveau"
  step "Hinted handoff désactivé sur les 3 nœuds, pour observer une divergence réelle entre réplicas"
  for i in 0 1 2; do echo "\$ kubectl exec cassandra-$i -- nodetool disablehandoff"; k exec "cassandra-$i" -- nodetool disablehandoff; done
  step "État initial : v1 écrite en ALL (3 réplicas)"
  cql cassandra-0 ALL "INSERT INTO $T (id, value) VALUES ('s5', 'v1');"
  step "cassandra-2 isolé, v2 écrite en ONE : l'écriture est validée sans lui"
  isolate cassandra-0 cassandra-2
  nodes
  cql cassandra-0 ONE "INSERT INTO $T (id, value) VALUES ('s5', 'v2');"
  cql cassandra-0 QUORUM "SELECT id, value, writetime(value) FROM $T WHERE id = 's5';"
  rejoin cassandra-2
  step "Lecture ONE avec cassandra-2 comme seul réplica joignable"
  isolate cassandra-2 cassandra-0 cassandra-1
  nodes cassandra-2
  cql_traced cassandra-2 ONE "SELECT id, value, writetime(value) FROM $T WHERE id = 's5';"
  cql cassandra-2 QUORUM "SELECT id, value FROM $T WHERE id = 's5';"
  rejoin cassandra-0 cassandra-1
  step "Cluster complet : lectures QUORUM puis ALL depuis cassandra-2"
  nodes
  cql_traced cassandra-2 QUORUM "SELECT id, value, writetime(value) FROM $T WHERE id = 's5';"
  cql_traced cassandra-2 ALL "SELECT id, value, writetime(value) FROM $T WHERE id = 's5';"
  step "Réplica cassandra-2 seul, après la lecture ALL (read repair)"
  isolate cassandra-2 cassandra-0 cassandra-1
  cql cassandra-2 ONE "SELECT id, value, writetime(value) FROM $T WHERE id = 's5';"
  rejoin cassandra-0 cassandra-1
  for i in 0 1 2; do k exec "cassandra-$i" -- nodetool enablehandoff; done
  echo "Hinted handoff réactivé."
  ;;
esac; done

echo
echo "Fin : $(date '+%d/%m/%Y %H:%M:%S')"
