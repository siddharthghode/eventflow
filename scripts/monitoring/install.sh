#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl
require_cmd helm
require_cmd python3

MON_NS="${EVENTFLOW_MONITORING_NAMESPACE:-monitoring}"
KPS_VERSION="${KPS_CHART_VERSION:-96.11.1}"
LOKI_VERSION="${LOKI_CHART_VERSION:-7.8.0}"
ALLOY_VERSION="${ALLOY_CHART_VERSION:-1.17.0}"
KAFKA_EXPORTER_VERSION="${KAFKA_EXPORTER_CHART_VERSION:-4.2.0}"

VALUES_DIR="${REPO_ROOT}/gitops/environments/local"

wait_for_api

log "Ensuring namespace '${MON_NS}' exists..."
kubectl --context "$CONTEXT" create namespace "$MON_NS" --dry-run=client -o yaml | \
  kubectl --context "$CONTEXT" apply -f -

if kubectl --context "$CONTEXT" -n "$MON_NS" get secret grafana-admin-credentials >/dev/null 2>&1; then
  log "Keeping existing secret 'grafana-admin-credentials' in namespace '${MON_NS}'."
else
  log "Generating random local Grafana admin secret in namespace '${MON_NS}'..."
  grafana_pw="$(python3 -c 'import secrets; print(secrets.token_urlsafe(20))')"
  kubectl --context "$CONTEXT" -n "$MON_NS" create secret generic grafana-admin-credentials \
    --from-literal=admin-user=admin \
    --from-literal=admin-password="$grafana_pw" \
    --dry-run=client -o yaml | kubectl --context "$CONTEXT" apply -f -
fi

log "Ensuring Helm repositories are available..."
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo add grafana https://grafana.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community grafana

log "Installing/upgrading kube-prometheus-stack (${KPS_VERSION})..."
helm --kube-context "$CONTEXT" upgrade --install kps prometheus-community/kube-prometheus-stack \
  --version "$KPS_VERSION" \
  --namespace "$MON_NS" \
  -f "${VALUES_DIR}/monitoring-values.yaml" \
  --wait --timeout 5m

log "Installing/upgrading Loki (${LOKI_VERSION}, SingleBinary)..."
helm --kube-context "$CONTEXT" upgrade --install loki grafana/loki \
  --version "$LOKI_VERSION" \
  --namespace "$MON_NS" \
  -f "${VALUES_DIR}/loki-values.yaml" \
  --wait --timeout 5m

log "Installing/upgrading Grafana Alloy (${ALLOY_VERSION}, DaemonSet)..."
helm --kube-context "$CONTEXT" upgrade --install alloy grafana/alloy \
  --version "$ALLOY_VERSION" \
  --namespace "$MON_NS" \
  -f "${VALUES_DIR}/alloy-values.yaml" \
  --wait --timeout 5m

log "Installing/upgrading Kafka Exporter (${KAFKA_EXPORTER_VERSION})..."
helm --kube-context "$CONTEXT" upgrade --install kafka-exporter prometheus-community/prometheus-kafka-exporter \
  --version "$KAFKA_EXPORTER_VERSION" \
  --namespace "$MON_NS" \
  -f "${VALUES_DIR}/kafka-exporter-values.yaml" \
  --wait --timeout 3m

log "Applying EventFlow ServiceMonitors, PrometheusRules, and provisioned Grafana dashboards..."
kubectl --context "$CONTEXT" apply -k "${REPO_ROOT}/monitoring"

log "Monitoring stack installed in namespace '${MON_NS}'."
log "Access locally via: ./scripts/monitoring/port-forward.sh grafana|prometheus|alertmanager|loki"
