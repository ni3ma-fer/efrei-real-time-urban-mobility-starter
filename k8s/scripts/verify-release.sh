#!/usr/bin/env bash
# Vérifie qu'une release tourne correctement. S'exécute SUR LA VM.
#   bash verify-release.sh <tag>
# Échoue (code ≠ 0) au premier contrôle non satisfait.
set -euo pipefail

TAG="${1:?usage: verify-release.sh <tag>}"
NS=urban-mobility
API=http://127.0.0.1:30080
DASHBOARD=http://127.0.0.1:30501
PROMETHEUS=http://127.0.0.1:30090
GRAFANA=http://127.0.0.1:30300

# Le déploiement suspend la collecte planifiée ; elle reprend dès la fin de la vérification.
trap 'kubectl -n "$NS" patch cronjob etl -p "{\"spec\":{\"suspend\":false}}" >/dev/null 2>&1 || true' EXIT

ok()   { echo "  OK   $*"; }
fail() { echo "  ÉCHEC $*" >&2; exit 1; }

echo "Vérification de la release $TAG"

# 1. Les Deployments exécutent bien les images de cette release.
for d in api dashboard; do
  image=$(kubectl -n "$NS" get deployment "$d" -o jsonpath='{.spec.template.spec.containers[0].image}')
  [[ "$image" == *":$TAG" ]] || fail "$d utilise $image au lieu du tag $TAG"
  ready=$(kubectl -n "$NS" get deployment "$d" -o jsonpath='{.status.readyReplicas}')
  wanted=$(kubectl -n "$NS" get deployment "$d" -o jsonpath='{.spec.replicas}')
  [[ "${ready:-0}" == "$wanted" ]] || fail "$d : ${ready:-0}/$wanted pods prêts"
  ok "$d : $image, $ready/$wanted pods prêts"
done
cron_image=$(kubectl -n "$NS" get cronjob etl -o jsonpath='{.spec.jobTemplate.spec.template.spec.containers[0].image}')
[[ "$cron_image" == *":$TAG" ]] || fail "CronJob etl utilise $cron_image"
ok "CronJob etl : $cron_image"

# 2. Cassandra : 3 nœuds « Up/Normal » dans l'anneau.
up=$(kubectl -n "$NS" exec cassandra-0 -- nodetool status 2>/dev/null | grep -c '^UN' || true)
[[ "$up" == "3" ]] || fail "Cassandra : $up nœud(s) UN sur 3"
ok "Cassandra : 3 nœuds UN"

# 3. Une collecte ETL de bout en bout avec cette release.
job="etl-verify-${TAG//./-}-$(date +%s)"
kubectl -n "$NS" create job "$job" --from=cronjob/etl >/dev/null
if ! kubectl -n "$NS" wait --for=condition=complete "job/$job" --timeout=240s >/dev/null; then
  kubectl -n "$NS" logs "job/$job" --tail=30 >&2 || true
  fail "collecte ETL $job non terminée"
fi
kubectl -n "$NS" delete job "$job" --wait=false >/dev/null
ok "collecte ETL $job terminée"

# 4. API : santé complète (PostgreSQL et Cassandra) et données présentes.
health=""
for _ in $(seq 1 12); do
  health=$(curl -fsS "$API/api/health" || true)
  [[ "$health" == *'"status":"ok"'* ]] && break
  sleep 5
done
[[ "$health" == *'"status":"ok"'* ]] || fail "santé de l'API : $health"
ok "API $API/api/health : $health"

latest=$(curl -fsS "$API/api/ingestions/latest") || fail "pas de dernière ingestion"
[[ "$latest" == *'"status":"success"'* ]] || fail "dernière ingestion : $latest"
total=$(curl -fsS "$API/api/kpis" | sed -n 's/.*"total_vehicles":\([0-9]*\).*/\1/p')
[[ "${total:-0}" -gt 0 ]] || fail "aucun véhicule dans /api/kpis"
ok "dernière ingestion réussie, $total véhicules"

# 5. Dashboard.
curl -fsS -o /dev/null "$DASHBOARD/_stcore/health" || fail "dashboard injoignable"
ok "dashboard $DASHBOARD"

# 6. Supervision : Prometheus prêt et ses cibles collectées, Grafana en ligne.
if kubectl get namespace monitoring >/dev/null 2>&1; then
  curl -fsS -o /dev/null "$PROMETHEUS/-/ready" || fail "Prometheus non prêt"
  targets=$(curl -fsS "$PROMETHEUS/api/v1/targets?state=active")
  # grep sort en 1 quand il ne trouve rien (aucune cible down) : avec pipefail, cela
  # arrêterait le script sans message. Le comptage tolère donc l'absence de résultat.
  up_count=$(grep -o '"health":"up"' <<<"$targets" | wc -l) || true
  down_count=$(grep -o '"health":"down"' <<<"$targets" | wc -l) || true
  [[ "$up_count" -gt 0 && "$down_count" -eq 0 ]] || fail "Prometheus : $up_count cible(s) up, $down_count down"
  ok "Prometheus $PROMETHEUS : $up_count cibles collectées, aucune en échec"
  curl -fsS "$GRAFANA/api/health" | grep -q '"database": *"ok"' || fail "Grafana injoignable"
  ok "Grafana $GRAFANA"
fi

# Une release refusée une fois (ex. VM saturée pendant son déploiement) puis vérifiée
# avec succès redevient une cible possible pour « rollback.sh previous ».
FAILED_LOG="$HOME/urban-mobility/failed-releases.log"
if [[ -f "$FAILED_LOG" ]] && grep -qxF "$TAG" "$FAILED_LOG"; then
  grep -vxF "$TAG" "$FAILED_LOG" > "$FAILED_LOG.tmp" || true
  mv "$FAILED_LOG.tmp" "$FAILED_LOG"
  echo "  $TAG retirée de failed-releases.log"
fi

echo "Release $TAG vérifiée."
