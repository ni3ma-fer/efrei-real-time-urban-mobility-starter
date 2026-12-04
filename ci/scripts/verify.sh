#!/usr/bin/env bash
# Étape Jenkins « Vérification » : contrôles post-déploiement exécutés sur la VM.
set -euo pipefail
source "$(dirname "$0")/remote.sh"
: "${IMAGE_TAG:?IMAGE_TAG non défini}"

remote "bash ${RELEASE_DIR}/scripts/verify-release.sh ${IMAGE_TAG}"
