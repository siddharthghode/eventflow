#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_docker
require_cmd kind
require_cmd kubectl

if grep -Fxq "$CLUSTER_NAME" < <(kind get clusters 2>/dev/null); then
  log "Kind cluster '${CLUSTER_NAME}' already exists."
  exit 0
fi

[[ -f "$KIND_CONFIG" ]] || die "Kind config not found: $KIND_CONFIG"
log "Creating Kind cluster '${CLUSTER_NAME}' from ${KIND_CONFIG}..."
kind create cluster --name "$CLUSTER_NAME" --config "$KIND_CONFIG"
wait_for_api
kubectl --context "$CONTEXT" get nodes -o wide
