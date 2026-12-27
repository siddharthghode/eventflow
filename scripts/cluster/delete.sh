#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kind

if ! grep -Fxq "$CLUSTER_NAME" < <(kind get clusters 2>/dev/null); then
  log "Kind cluster '${CLUSTER_NAME}' does not exist."
  exit 0
fi

confirm_destructive "WARNING: Delete Kind cluster '${CLUSTER_NAME}' and ALL its PVCs/data?"
log "Deleting Kind cluster '${CLUSTER_NAME}'..."
kind delete cluster --name "$CLUSTER_NAME"
