#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl
ensure_namespace_and_secret

log "Applying Kustomize manifests from ${KUSTOMIZE_DIR}..."
kubectl --context "$CONTEXT" apply -k "$KUSTOMIZE_DIR"
wait_for_workloads
log "Kustomize deployment is ready in namespace '${NAMESPACE}'."
