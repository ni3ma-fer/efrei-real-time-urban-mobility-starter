#!/usr/bin/env bash
# Rollback depuis Jenkins : exécute ~/urban-mobility/bin/rollback.sh sur la VM.
#   ci/scripts/rollback.sh                      # release précédente
#   ci/scripts/rollback.sh 1.0.0-c7331c0        # release précise
#   ci/scripts/rollback.sh previous <tag>       # précédente en écartant <tag> (échec de déploiement)
set -euo pipefail
source "$(dirname "$0")/remote.sh"

TARGET="${1:-previous}"
EXCLUDE="${2:-}"
remote "REGISTRY=${REGISTRY:-naimfer} bash urban-mobility/bin/rollback.sh ${TARGET} ${EXCLUDE}"
