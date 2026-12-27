#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_docker
require_cmd kind
require_cmd kubectl

# Kind has no native `kind start`; resume the cluster's Docker node container(s).
if ! grep -Fxq "$CLUSTER_NAME" < <(kind get clusters 2>/dev/null); then
  die "Kind cluster '${CLUSTER_NAME}' does not exist. Run ./scripts/cluster/create.sh first."
fi

nodes="$(kind get nodes --name "$CLUSTER_NAME")"
[[ -n "$nodes" ]] || die "No Docker node containers found for Kind cluster '${CLUSTER_NAME}'."

for node in $nodes; do
  if [[ "$(docker inspect -f '{{.State.Running}}' "$node")" != "true" ]]; then
    log "Starting Kind node container '${node}'..."
    docker start "$node" >/dev/null
  else
    log "Kind node container '${node}' is already running."
  fi
done

wait_for_api
for node in $nodes; do
  kubectl --context "$CONTEXT" wait --for=condition=Ready "node/${node}" --timeout=120s >/dev/null
done
kubectl --context "$CONTEXT" get nodes -o wide
