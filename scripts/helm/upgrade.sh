#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd helm
require_cmd kubectl

log "Upgrading Helm release '${RELEASE_NAME}' in namespace '${NAMESPACE}'..."
helm --kube-context "$CONTEXT" upgrade "$RELEASE_NAME" "$HELM_CHART_DIR" \
  --namespace "$NAMESPACE" \
  -f "$HELM_VALUES_LOCAL" \
  "$@"

wait_for_workloads
log "Helm release '${RELEASE_NAME}' upgraded successfully."
helm --kube-context "$CONTEXT" history "$RELEASE_NAME" -n "$NAMESPACE" --max 5
