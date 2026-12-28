#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl
MON_NS="${EVENTFLOW_MONITORING_NAMESPACE:-monitoring}"
TARGET="${1:-grafana}"

case "$TARGET" in
  grafana)
    PORT="${GRAFANA_LOCAL_PORT:-3000}"
    log "Forwarding Grafana -> http://127.0.0.1:${PORT} (Ctrl-C to stop)"
    log "Retrieve password: kubectl --context ${CONTEXT} -n ${MON_NS} get secret grafana-admin-credentials -o jsonpath='{.data.admin-password}' | base64 -d; echo"
    exec kubectl --context "$CONTEXT" -n "$MON_NS" port-forward svc/kps-grafana "${PORT}:80"
    ;;
  prometheus)
    PORT="${PROMETHEUS_LOCAL_PORT:-9090}"
    log "Forwarding Prometheus -> http://127.0.0.1:${PORT} (Ctrl-C to stop)"
    exec kubectl --context "$CONTEXT" -n "$MON_NS" port-forward svc/kps-prometheus "${PORT}:9090"
    ;;
  alertmanager)
    PORT="${ALERTMANAGER_LOCAL_PORT:-9093}"
    log "Forwarding Alertmanager -> http://127.0.0.1:${PORT} (Ctrl-C to stop)"
    exec kubectl --context "$CONTEXT" -n "$MON_NS" port-forward svc/kps-alertmanager "${PORT}:9093"
    ;;
  loki)
    PORT="${LOKI_LOCAL_PORT:-3100}"
    log "Forwarding Loki API -> http://127.0.0.1:${PORT} (Ctrl-C to stop)"
    exec kubectl --context "$CONTEXT" -n "$MON_NS" port-forward svc/loki "${PORT}:3100"
    ;;
  *)
    die "Usage: $0 [grafana|prometheus|alertmanager|loki]"
    ;;
esac
