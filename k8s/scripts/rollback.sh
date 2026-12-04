#!/usr/bin/env bash
# Revient à une release déjà déployée. S'exécute SUR LA VM.
#
#   bash ~/urban-mobility/bin/rollback.sh                 # release précédente
#   bash ~/urban-mobility/bin/rollback.sh 1.0.0-c7331c0   # release précise
#   bash ~/urban-mobility/bin/rollback.sh previous <tag>  # précédente, en écartant <tag>
#                                                          # (utilisé par Jenkins après un échec :
#                                                          #  <tag> est inscrit dans failed-releases.log)
#
# Un rollback redéploie la release cible avec SES propres manifests (dossier conservé
# sur la VM) et SES images (tag immuable sur Docker Hub), puis la vérifie.
set -euo pipefail

HOME_DIR="$HOME/urban-mobility"
NS=urban-mobility
TARGET="${1:-previous}"
EXCLUDE="${2:-$(cat "$HOME_DIR/current" 2>/dev/null || true)}"
REGISTRY="${REGISTRY:-naimfer}"
# Releases en échec : déployées (donc dans releases.log) mais refusées à la vérification.
# « previous » ne les choisit jamais ; un tag explicite reste possible.
FAILED_LOG="$HOME_DIR/failed-releases.log"

log() { echo "[rollback $(date +%H:%M:%S)] $*"; }
# Quoi qu'il arrive, la collecte planifiée (suspendue par le déploiement) est réactivée.
trap 'kubectl -n "$NS" patch cronjob etl -p "{\"spec\":{\"suspend\":false}}" >/dev/null 2>&1 || true' EXIT
fail() { echo "[rollback] ÉCHEC : $*" >&2; exit 1; }

if [[ -n "${2:-}" ]]; then
  echo "$2" >> "$FAILED_LOG"
fi

if [[ "$TARGET" == "previous" ]]; then
  # Dernière release déployée, ni écartée maintenant, ni en échec par le passé.
  TARGET=$(awk '{print $2}' "$HOME_DIR/releases.log" 2>/dev/null \
    | grep -vxF -f <(printf '%s\n' "${EXCLUDE:-}"; cat "$FAILED_LOG" 2>/dev/null) | tail -n 1 || true)
  [[ -n "$TARGET" ]] || fail "aucune release précédente dans $HOME_DIR/releases.log"
fi

RELEASE="$HOME_DIR/releases/$TARGET"
[[ -f "$RELEASE/scripts/deploy-release.sh" ]] || fail "release $TARGET inconnue (dossier $RELEASE absent)"

log "Retour à la release $TARGET (release écartée : ${EXCLUDE:-aucune})"
kubectl -n "$NS" get deployment api -o jsonpath='  avant : {.spec.template.spec.containers[0].image}{"\n"}' 2>/dev/null || true

bash "$RELEASE/scripts/deploy-release.sh" "$TARGET" "$REGISTRY"

for d in api dashboard; do
  kubectl -n "$NS" annotate "deployment/$d" kubernetes.io/change-cause="rollback vers $TARGET" --overwrite >/dev/null
done
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $TARGET (écartée : ${EXCLUDE:-aucune})" >> "$HOME_DIR/rollbacks.log"

# Vérification avec le script le plus récent (mêmes contrôles qu'après un déploiement).
bash "$HOME_DIR/bin/verify-release.sh" "$TARGET"
log "Rollback vers $TARGET terminé et vérifié"
