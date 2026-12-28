#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd helm
require_cmd kubectl

ARGOCD_NAMESPACE="${EVENTFLOW_ARGOCD_NAMESPACE:-argocd}"
ARGOCD_CHART_VERSION="${ARGOCD_CHART_VERSION:-10.20.14}"

log "Adding/updating argo Helm repository..."
helm repo add argo https://argoproj.github.io/argo-helm --force-update >/dev/null
helm repo update argo >/dev/null

log "Installing/upgrading Argo CD chart ${ARGOCD_CHART_VERSION} in namespace '${ARGOCD_NAMESPACE}' (ClusterIP only)..."
helm --kube-context "$CONTEXT" upgrade --install argocd argo/argo-cd \
  --namespace "$ARGOCD_NAMESPACE" \
  --create-namespace \
  --version "$ARGOCD_CHART_VERSION" \
  --set server.service.type=ClusterIP \
  --wait \
  --timeout 5m

log "Waiting for Argo CD core workloads..."
kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" rollout status deploy/argocd-server --timeout=180s
kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" rollout status deploy/argocd-repo-server --timeout=180s
kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" rollout status statefulset/argocd-application-controller --timeout=180s

kubectl --context "$CONTEXT" -n "$ARGOCD_NAMESPACE" get pods
log "Argo CD is ready in namespace '${ARGOCD_NAMESPACE}' (never exposed publicly)."
log "Access dashboard: ./scripts/gitops/port-forward-argocd.sh  (https://127.0.0.1:8082)"
log "Retrieve admin password manually:"
log "  kubectl --context ${CONTEXT} -n ${ARGOCD_NAMESPACE} get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo"
