#!/usr/bin/env bash
# Crée la VM Multipass qui héberge le cluster K3s (idempotent : ne fait rien si elle existe).
#   bash k8s/vm/create-vm.sh
# Variables : VM_NAME, VM_CPUS, VM_MEMORY, VM_DISK (valeurs par défaut ci-dessous).
set -euo pipefail

VM_NAME="${VM_NAME:-urban-mobility-k3s}"
VM_CPUS="${VM_CPUS:-4}"
VM_MEMORY="${VM_MEMORY:-9G}"
VM_DISK="${VM_DISK:-30G}"
IMAGE="24.04"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
KEY="$ROOT/ci/secrets/k8s_deploy_ed25519"

if multipass info "$VM_NAME" >/dev/null 2>&1; then
  echo "La VM $VM_NAME existe déjà :"
  multipass info "$VM_NAME" | grep -E "State|IPv4|Memory|Disk"
  exit 0
fi

# Clé dédiée au déploiement Jenkins -> VM (distincte des clés personnelles).
if [ ! -f "$KEY" ]; then
  mkdir -p "$(dirname "$KEY")"
  ssh-keygen -q -t ed25519 -N "" -C "jenkins-deploy@urban-mobility" -f "$KEY"
fi

CLOUD_INIT="$(mktemp)"
trap 'rm -f "$CLOUD_INIT"' EXIT
sed "s|__DEPLOY_PUBLIC_KEY__|$(cat "$KEY.pub")|" "$ROOT/k8s/vm/cloud-init.yaml" > "$CLOUD_INIT"

multipass launch "$IMAGE" --name "$VM_NAME" --cpus "$VM_CPUS" --memory "$VM_MEMORY" --disk "$VM_DISK" \
  --cloud-init "$CLOUD_INIT" --timeout 900

multipass exec "$VM_NAME" -- cloud-init status --wait >/dev/null
multipass exec "$VM_NAME" -- kubectl wait --for=condition=Ready node --all --timeout=180s
multipass exec "$VM_NAME" -- kubectl get nodes -o wide
echo "IP de la VM : $(multipass info "$VM_NAME" --format json | jq -r ".info[\"$VM_NAME\"].ipv4[0]" 2>/dev/null || multipass info "$VM_NAME" | awk '/IPv4/{print $2}')"
