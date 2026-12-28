#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOADTEST_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${LOADTEST_DIR}/.." && pwd)"
# shellcheck source=/dev/null
source "${REPO_ROOT}/scripts/lib/common.sh"

require_cmd kubectl

echo "=== Snapshot ($(date -u +%Y-%m-%dT%H:%M:%SZ)) ==="

echo "--- kubectl top nodes ---"
kubectl --context "${CONTEXT}" top nodes 2>&1 || echo "metrics-server unavailable"

echo "--- kubectl top pods -n ${NAMESPACE} ---"
kctl top pods 2>&1 || echo "pod metrics unavailable"

echo "--- HPA & KEDA ScaledObject ---"
kctl get hpa,scaledobject -o wide 2>&1

echo "--- Replicas ---"
kctl get deploy -o custom-columns='NAME:.metadata.name,DESIRED:.spec.replicas,READY:.status.readyReplicas,AVAILABLE:.status.availableReplicas'

echo "--- Kafka consumer lag (eventflow-notification-workers) ---"
kctl exec statefulset/kafka -- /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka.eventflow.svc.cluster.local:9092 \
  --describe --group eventflow-notification-workers 2>&1 || true

echo "--- PostgreSQL counts & outbox backlog ---"
kctl exec statefulset/postgres -- psql -U eventflow -d eventflow -c "
SELECT 'notifications' AS category, status, count(*) FROM notifications_notification GROUP BY status
UNION ALL
SELECT 'outbox' AS category, status, count(*) FROM notifications_outboxevent GROUP BY status
UNION ALL
SELECT 'deliveries' AS category, status, count(*) FROM notifications_notificationdelivery GROUP BY status
ORDER BY category, status;
" 2>&1 || true

echo "--- PostgreSQL active connections ---"
kctl exec statefulset/postgres -- psql -U eventflow -d eventflow -c "
SELECT state, count(*) FROM pg_stat_activity WHERE datname = 'eventflow' GROUP BY state ORDER BY state;
" 2>&1 || true

echo "--- Redis stats (hits/misses/memory) ---"
kctl exec deploy/redis -- redis-cli INFO stats 2>&1 | grep -E 'keyspace_hits|keyspace_misses|total_commands_processed|instantaneous_ops_per_sec' || true
kctl exec deploy/redis -- redis-cli INFO memory 2>&1 | grep -E 'used_memory_human|maxmemory_human' || true
kctl exec deploy/redis -- redis-cli INFO clients 2>&1 | grep -E 'connected_clients' || true
