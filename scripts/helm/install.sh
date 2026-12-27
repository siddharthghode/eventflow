#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd helm
require_cmd kubectl

ensure_namespace_and_secret

log "Linting Helm chart ${HELM_CHART_DIR}..."
helm lint "$HELM_CHART_DIR" -f "$HELM_VALUES_LOCAL"

log "Installing/upgrading Helm release '${RELEASE_NAME}' in namespace '${NAMESPACE}'..."
# Do NOT pass --wait on initial install: migration/kafka-init are post-install hooks and
# backend/worker initContainers wait for migrated schema and topic.
helm --kube-context "$CONTEXT" upgrade --install "$RELEASE_NAME" "$HELM_CHART_DIR" \
  --namespace "$NAMESPACE" \
  --create-namespace \
  -f "$HELM_VALUES_LOCAL" \
  "$@"

wait_for_workloads
log "Helm release '${RELEASE_NAME}' is ready."
helm --kube-context "$CONTEXT" status "$RELEASE_NAME" -n "$NAMESPACE"
