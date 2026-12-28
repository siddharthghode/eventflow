#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl

ARGOCD_NAMESPACE="${EVENTFLOW_ARGOCD_NAMESPACE:-argocd}"
LOCAL_PORT="${1:-8082}"

log "Forwarding https://127.0.0.1:${LOCAL_PORT} -> svc/argocd-server:443 in namespace '${ARGOCD_NAMESPACE}' (Ctrl-C to stop)..."
log "Note: Local Kind uses Argo CD's self-signed TLS cert; accept the browser warning for 127.0.0.1 only."
kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" port-forward --address 127.0.0.1 svc/argocd-server "${LOCAL_PORT}:443"
