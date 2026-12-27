#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_docker
require_cmd kind

# Kind has no native `kind stop`; stopping node containers preserves PVCs and cluster state.
if ! grep -Fxq "$CLUSTER_NAME" < <(kind get clusters 2>/dev/null); then
  log "Kind cluster '${CLUSTER_NAME}' does not exist."
  exit 0
fi

nodes="$(kind get nodes --name "$CLUSTER_NAME")"
for node in $nodes; do
  if docker container inspect "$node" >/dev/null 2>&1; then
    docker stop "$node" >/dev/null
    log "Stopped Kind node container '${node}'. Cluster state and PVCs are retained."
  fi
done
