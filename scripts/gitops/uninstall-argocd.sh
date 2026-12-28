#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd helm
require_cmd kubectl

ARGOCD_NAMESPACE="${EVENTFLOW_ARGOCD_NAMESPACE:-argocd}"

confirm_destructive "Uninstall Argo CD from namespace '${ARGOCD_NAMESPACE}' (EventFlow workloads, PVCs, and data will be KEPT)?"

if kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" get application.argoproj.io eventflow >/dev/null 2>&1; then
  log "Removing Argo CD Application 'eventflow' with --cascade=orphan so EventFlow workloads and data remain intact..."
  kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" delete application.argoproj.io eventflow --cascade=orphan
fi

log "Uninstalling Helm release 'argocd' from namespace '${ARGOCD_NAMESPACE}'..."
helm --kube-context "$CONTEXT" uninstall argocd -n "$ARGOCD_NAMESPACE" || true
log "Argo CD uninstalled. EventFlow namespace '${NAMESPACE}', PVCs, PostgreSQL, and Kafka data were untouched."
