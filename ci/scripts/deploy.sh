#!/usr/bin/env bash
# Étape Jenkins « Déploiement K3s » : copie les manifests de ce commit sur la VM
# (un dossier par release, conservé pour le rollback) puis lance le déploiement.
set -euo pipefail
source "$(dirname "$0")/remote.sh"
: "${IMAGE_TAG:?IMAGE_TAG non défini}"

echo "Copie de la release ${IMAGE_TAG} vers ${REMOTE}:${RELEASE_DIR}"
tar -C k8s -czf - base scripts monitoring | remote "mkdir -p ${RELEASE_DIR} && tar -C ${RELEASE_DIR} -xzf -"

remote "bash ${RELEASE_DIR}/scripts/deploy-release.sh ${IMAGE_TAG} ${REGISTRY:-naimfer}"
