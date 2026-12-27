#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd helm
require_cmd kubectl

KEDA_NAMESPACE="${EVENTFLOW_KEDA_NAMESPACE:-keda}"
KEDA_CHART_VERSION="${KEDA_CHART_VERSION:-2.21.2}"

log "Adding/updating kedacore Helm repository..."
helm repo add kedacore https://kedacore.github.io/charts --force-update >/dev/null
helm repo update kedacore >/dev/null

log "Installing/upgrading KEDA chart version ${KEDA_CHART_VERSION} in namespace '${KEDA_NAMESPACE}'..."
helm --kube-context "$CONTEXT" upgrade --install keda kedacore/keda \
  --namespace "$KEDA_NAMESPACE" \
  --create-namespace \
  --version "$KEDA_CHART_VERSION" \
  --wait \
  --timeout 5m

kubectl --context "$CONTEXT" get pods -n "$KEDA_NAMESPACE"
kubectl --context "$CONTEXT" get crd | grep keda.sh || true
log "KEDA is ready in namespace '${KEDA_NAMESPACE}'."
