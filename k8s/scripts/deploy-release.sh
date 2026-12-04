#!/usr/bin/env bash
# Déploie une release sur le cluster K3s. S'exécute SUR LA VM, depuis le dossier de la
# release copié par Jenkins (~/urban-mobility/releases/<tag>/).
#   bash deploy-release.sh <tag> [registre]      ex. bash deploy-release.sh 1.0.0-3a186d1 naimfer
set -euo pipefail

TAG="${1:?usage: deploy-release.sh <tag> [registre]}"
REGISTRY="${2:-naimfer}"
NS=urban-mobility
RELEASE_DIR="$(cd "$(dirname "$0")/.." && pwd)"
HOME_DIR="$HOME/urban-mobility"

log() { echo "[deploy $(date +%H:%M:%S)] $*"; }

# 1. Overlay de la release : le socle + les images du build (tag immuable).
mkdir -p "$RELEASE_DIR/overlay"
cat > "$RELEASE_DIR/overlay/kustomization.yaml" <<EOF
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../base
images:
  - name: naimfer/mobility-api
    newName: ${REGISTRY}/mobility-api
    newTag: "${TAG}"
  - name: naimfer/mobility-etl
    newName: ${REGISTRY}/mobility-etl
    newTag: "${TAG}"
  - name: naimfer/mobility-dashboard
    newName: ${REGISTRY}/mobility-dashboard
    newTag: "${TAG}"
EOF

# 2. Namespace et Secret. Le mot de passe PostgreSQL est généré sur la VM au premier
#    déploiement et n'existe que dans le cluster (jamais dans Git ni dans Jenkins).
kubectl apply -f "$RELEASE_DIR/base/namespace.yaml"
if ! kubectl -n "$NS" get secret mobility-db >/dev/null 2>&1; then
  kubectl -n "$NS" create secret generic mobility-db \
    --from-literal=POSTGRES_PASSWORD="$(openssl rand -hex 24)"
  log "Secret mobility-db créé"
fi

# 2 bis. Pas de collecte planifiée pendant le déploiement et la vérification : sur une VM de
#    4 vCPU, une collecte (≈ 5 000 écritures sur 3 nœuds Cassandra) qui tombe en même temps
#    que le démarrage des nouveaux pods et que la collecte de vérification sature le
#    processeur et fait expirer des écritures (builds #15 et #17). verify-release.sh
#    réactive le CronJob à sa sortie, que la vérification réussisse ou non.
kubectl -n "$NS" patch cronjob etl -p '{"spec":{"suspend":true}}' >/dev/null 2>&1 || true
for j in $(kubectl -n "$NS" get jobs -o jsonpath='{range .items[?(@.status.active)]}{.metadata.name}{" "}{end}' 2>/dev/null); do
  log "Attente de la collecte en cours $j"
  kubectl -n "$NS" wait --for=condition=complete "job/$j" --timeout=240s >/dev/null 2>&1 || true
done

# 3. Application des manifests.
log "Déploiement de la release $TAG"
kubectl apply -k "$RELEASE_DIR/overlay"

# Motif du déploiement, visible dans « kubectl rollout history » (utile au rollback).
for d in api dashboard; do
  kubectl -n "$NS" annotate "deployment/$d" kubernetes.io/change-cause="release $TAG" --overwrite >/dev/null
done

# 3 bis. Supervision (Prometheus, Grafana) : namespace monitoring. Les releases antérieures
#    au monitoring n'ont pas ce dossier ; un rollback vers elles laisse la supervision en place.
if [[ -d "$RELEASE_DIR/monitoring" ]]; then
  kubectl apply -f "$RELEASE_DIR/monitoring/namespace.yaml"
  if ! kubectl -n monitoring get secret grafana-admin >/dev/null 2>&1; then
    kubectl -n monitoring create secret generic grafana-admin       --from-literal=admin-password="$(openssl rand -hex 16)"
    log "Secret grafana-admin créé"
  fi
  log "Déploiement de la supervision"
  kubectl apply -k "$RELEASE_DIR/monitoring"
fi

# 4. Attente : bases d'abord (Cassandra démarre ses nœuds un par un), puis l'application.
kubectl -n "$NS" rollout status statefulset/postgres --timeout=300s
kubectl -n "$NS" rollout status statefulset/cassandra --timeout=900s
kubectl -n "$NS" rollout status deployment/api --timeout=300s
kubectl -n "$NS" rollout status deployment/dashboard --timeout=300s
if [[ -d "$RELEASE_DIR/monitoring" ]]; then
  for d in kube-state-metrics prometheus grafana; do
    kubectl -n monitoring rollout status "deployment/$d" --timeout=300s
  done
fi

# 5. Journal des releases (utilisé par rollback.sh) et scripts d'exploitation à jour
#    dans ~/urban-mobility/bin (rollback.sh, verify-release.sh).
mkdir -p "$HOME_DIR/bin"
cp "$RELEASE_DIR"/scripts/*.sh "$HOME_DIR/bin/"
echo "$TAG" > "$HOME_DIR/current"
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $TAG" >> "$HOME_DIR/releases.log"
log "Release $TAG déployée"
