#!/usr/bin/env bash
# Fonctions communes aux étapes Jenkins qui agissent sur la VM K3s par SSH.
# Variables (définies dans Jenkins, voir ci/jenkins/casc.yaml) :
#   K8S_HOST, K8S_SSH_PORT, K8S_SSH_USER ; la clé est chargée par sshagent('k8s-vm-ssh').
set -euo pipefail

: "${K8S_HOST:?K8S_HOST non défini}"
: "${IMAGE_TAG:?IMAGE_TAG non défini}"

REMOTE="${K8S_SSH_USER:-ubuntu}@${K8S_HOST}"
RELEASE_DIR="urban-mobility/releases/${IMAGE_TAG}"
# accept-new : l'empreinte de la VM est mémorisée au premier contact, puis vérifiée.
SSH_OPTS=(-p "${K8S_SSH_PORT:-22}" -o StrictHostKeyChecking=accept-new -o BatchMode=yes
          -o ConnectTimeout=15 -o ServerAliveInterval=30)

remote() {
  ssh "${SSH_OPTS[@]}" "$REMOTE" "$@"
}
