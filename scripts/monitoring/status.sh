#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl
MON_NS="${EVENTFLOW_MONITORING_NAMESPACE:-monitoring}"

log "=== Monitoring Namespace Pods (${MON_NS}) ==="
kubectl --context "$CONTEXT" -n "$MON_NS" get pods -o wide

log "=== Services (ClusterIP only) ==="
kubectl --context "$CONTEXT" -n "$MON_NS" get svc

log "=== PVCs ==="
kubectl --context "$CONTEXT" -n "$MON_NS" get pvc

log "=== ServiceMonitors & PrometheusRules ==="
kubectl --context "$CONTEXT" -n "$MON_NS" get servicemonitor,prometheusrule

log "=== Provisioned EventFlow Dashboard ConfigMaps ==="
kubectl --context "$CONTEXT" -n "$MON_NS" get configmap -l grafana_dashboard=1

log "=== Argo CD Monitoring Applications (if applied) ==="
kubectl --context "$CONTEXT" -n argocd get applications -l app.kubernetes.io/part-of=eventflow-monitoring 2>/dev/null || true

log "=== Resource Usage (kubectl top) ==="
kubectl --context "$CONTEXT" top nodes 2>/dev/null || true
kubectl --context "$CONTEXT" top pods -n "$MON_NS" 2>/dev/null || true
