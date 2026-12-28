#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl

ARGOCD_NAMESPACE="${EVENTFLOW_ARGOCD_NAMESPACE:-argocd}"

printf '=== ARGOCD WORKLOADS (%s / %s) ===\n' "$CONTEXT" "$ARGOCD_NAMESPACE"
kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" get pods,services 2>/dev/null || printf 'Argo CD namespace not found.\n'

printf '\n=== ARGOCD CRDS ===\n'
kubectl --context "$CONTEXT" get crd | grep argoproj.io || printf 'No argoproj.io CRDs found.\n'

printf '\n=== ARGOCD APPLICATIONS ===\n'
kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" get applications.argoproj.io -o wide 2>/dev/null || printf 'No Applications found.\n'

if kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" get application.argoproj.io eventflow >/dev/null 2>&1; then
  printf '\n=== EVENTFLOW APPLICATION SUMMARY ===\n'
  kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" get application.argoproj.io eventflow \
    -o jsonpath='Sync: {.status.sync.status} (revision: {.status.sync.revision}){"\n"}Health: {.status.health.status}{"\n"}'
fi
