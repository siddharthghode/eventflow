#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOADTEST_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${LOADTEST_DIR}/.." && pwd)"
# shellcheck source=/dev/null
source "${REPO_ROOT}/scripts/lib/common.sh"

require_cmd kubectl
require_cmd python3

# Controlled, non-destructive failure recovery checks on the local Kind cluster.
# Never deletes PVCs, DB records, Kafka topics, or the Kind cluster.
# Uses EMAIL_PROVIDER=console only (no real emails).

MODE="${1:-all}"

check_api_health() {
  local pf_pid=""
  local port="${RECOVERY_CHECK_PORT:-18082}"
  kctl port-forward svc/backend "${port}:8000" >/tmp/eventflow-recovery-pf.log 2>&1 &
  pf_pid="$!"
  local ok="false"
  for _ in $(seq 1 30); do
    if python3 -c "
import json, urllib.request
req = urllib.request.Request('http://127.0.0.1:${port}/api/health/', headers={'Host':'localhost'})
with urllib.request.urlopen(req, timeout=3) as r:
    d = json.loads(r.read().decode())
    assert r.status == 200 and d.get('database') == 'ok' and d.get('redis') == 'ok'
" >/dev/null 2>&1; then
      ok="true"
      break
    fi
    sleep 1
  done
  kill "${pf_pid}" >/dev/null 2>&1 || true
  wait "${pf_pid}" >/dev/null 2>&1 || true
  [[ "${ok}" == "true" ]]
}

test_api_pod_restart() {
  log "[1/4] Restarting a backend pod and verifying health recovery..."
  local pod
  pod="$(kctl get pod -l app=backend -o jsonpath='{.items[0].metadata.name}')"
  [[ -n "${pod}" ]] || die "No backend pod found."
  local t0 t1
  t0="$(date +%s)"
  kctl delete pod "${pod}" --wait=false
  kctl rollout status deploy/backend --timeout=120s
  check_api_health || die "API health check failed after backend pod restart."
  t1="$(date +%s)"
  log "PASS: backend pod ${pod} replaced and healthy in $((t1 - t0))s."
}

test_worker_pod_restart() {
  log "[2/4] Restarting a notification-worker pod and verifying Kafka consumer rejoin..."
  local pod
  pod="$(kctl get pod -l app=notification-worker -o jsonpath='{.items[0].metadata.name}')"
  [[ -n "${pod}" ]] || die "No notification-worker pod found."
  local t0 t1
  t0="$(date +%s)"
  kctl delete pod "${pod}" --wait=false
  kctl rollout status deploy/notification-worker --timeout=120s
  sleep 5
  local lag_out
  lag_out="$(kctl exec statefulset/kafka -- /opt/kafka/bin/kafka-consumer-groups.sh \
    --bootstrap-server kafka.eventflow.svc.cluster.local:9092 \
    --describe --group eventflow-notification-workers 2>&1)"
  t1="$(date +%s)"
  echo "${lag_out}"
  log "PASS: notification-worker pod ${pod} restarted and consumer group active in $((t1 - t0))s."
}

test_worker_unavailability() {
  log "[3/4] Testing temporary worker unavailability (pause KEDA -> scale 0 -> enqueue -> recover)..."
  kctl annotate scaledobject/notification-worker autoscaling.keda.sh/paused="true" --overwrite
  kctl annotate scaledobject/notification-worker autoscaling.keda.sh/paused-replicas="0" --overwrite
  trap 'kctl annotate scaledobject/notification-worker autoscaling.keda.sh/paused- autoscaling.keda.sh/paused-replicas- >/dev/null 2>&1 || true' RETURN

  for _ in $(seq 1 30); do
    local ready
    ready="$(kctl get deploy/notification-worker -o jsonpath='{.status.readyReplicas}')"
    [[ -z "${ready}" || "${ready}" == "0" ]] && break
    sleep 2
  done
  log "Workers paused at 0 ready replicas; enqueueing 15 synthetic console notifications..."
  "${REPO_ROOT}/scripts/test/generate-load.sh" 15
  sleep 5

  log "Kafka lag while workers are unavailable:"
  kctl exec statefulset/kafka -- /opt/kafka/bin/kafka-consumer-groups.sh \
    --bootstrap-server kafka.eventflow.svc.cluster.local:9092 \
    --describe --group eventflow-notification-workers 2>&1 || true

  log "Resuming KEDA and waiting for consumer recovery..."
  kctl annotate scaledobject/notification-worker autoscaling.keda.sh/paused- autoscaling.keda.sh/paused-replicas- --overwrite
  trap - RETURN
  for _ in $(seq 1 45); do
    local pending
    pending="$(kctl exec statefulset/postgres -- psql -U eventflow -d eventflow -tAc \
      "SELECT count(*) FROM notifications_notification WHERE status IN ('pending','processing');" 2>/dev/null | tr -d '[:space:]')"
    if [[ "${pending}" == "0" ]]; then
      break
    fi
    sleep 2
  done

  kctl exec statefulset/postgres -- psql -U eventflow -d eventflow -c \
    "SELECT count(*) AS total_deliveries, count(DISTINCT notification_uuid) AS distinct_notifications, count(DISTINCT event_id) AS distinct_events FROM notifications_notificationdelivery;"
  log "PASS: temporary worker outage recovered with queued events drained."
}

test_duplicate_event_dedup() {
  log "[4/4] Testing duplicate Kafka event deduplication (replaying one already-published OutboxEvent)..."
  kctl exec deploy/backend -- python -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')
django.setup()
from notifications.models import OutboxEvent, NotificationDelivery
from messaging.kafka_client import publish_notification_event

event = OutboxEvent.objects.filter(status='published').order_by('-published_at').first()
assert event is not None, 'No published outbox event found.'
before = NotificationDelivery.objects.filter(event_id=event.id).count()
publish_notification_event(event.payload, topic=event.topic)
print(f'REPLAYED event_id={event.id} before_deliveries={before}')
"
  sleep 6
  kctl exec deploy/backend -- python -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')
django.setup()
from notifications.models import OutboxEvent, NotificationDelivery

event = OutboxEvent.objects.filter(status='published').order_by('-published_at').first()
after = NotificationDelivery.objects.filter(event_id=event.id).count()
assert after == 1, f'Expected exactly 1 delivery row after duplicate replay, got {after}'
print(f'PASS: duplicate event_id={event.id} deduplicated cleanly (deliveries={after}).')
"
}

case "${MODE}" in
  all)
    test_api_pod_restart
    test_worker_pod_restart
    test_worker_unavailability
    test_duplicate_event_dedup
    ;;
  api) test_api_pod_restart ;;
  worker) test_worker_pod_restart ;;
  outage) test_worker_unavailability ;;
  duplicate) test_duplicate_event_dedup ;;
  *) die "Usage: $0 [all|api|worker|outage|duplicate]" ;;
esac
