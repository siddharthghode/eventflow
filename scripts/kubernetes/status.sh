#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl

printf '=== NODES (%s) ===\n' "$CONTEXT"
kubectl --context "$CONTEXT" get nodes -o wide

printf '\n=== WORKLOADS (%s) ===\n' "$NAMESPACE"
kctl get pods,services,pvc,jobs

printf '\n=== AUTOSCALING (%s) ===\n' "$NAMESPACE"
kctl get hpa 2>/dev/null || printf 'No HPA resources found.\n'
if grep -q scaledobjects < <(kubectl --context "$CONTEXT" api-resources --api-group=keda.sh 2>/dev/null); then
  kctl get scaledobjects 2>/dev/null || printf 'No ScaledObject resources found.\n'
else
  printf 'KEDA CRDs not installed.\n'
fi

if kctl get statefulset kafka >/dev/null 2>&1; then
  printf '\n=== KAFKA CONSUMER GROUP LAG ===\n'
  kctl exec statefulset/kafka -- /opt/kafka/bin/kafka-consumer-groups.sh \
    --bootstrap-server "kafka.${NAMESPACE}.svc.cluster.local:9092" \
    --describe --group eventflow-notification-workers 2>/dev/null || \
  kctl exec statefulset/kafka -- /opt/kafka/bin/kafka-consumer-groups.sh \
    --bootstrap-server kafka:9092 \
    --describe --group eventflow-notification-workers 2>/dev/null || \
    printf 'Consumer group not initialized yet.\n'
fi

printf '\n=== METRICS (kubectl top) ===\n'
kubectl --context "$CONTEXT" top nodes 2>/dev/null || printf 'Metrics API unavailable.\n'
kctl top pods 2>/dev/null || true
