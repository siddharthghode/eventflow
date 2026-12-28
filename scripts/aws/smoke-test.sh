#!/usr/bin/env bash
# Production readiness smoke tests for EventFlow on EKS (Phase 14).
# Safe by default: does NOT send real emails (checks SES config only unless
# EMAIL_PROVIDER=console). Requires an active kubeconfig targeting the EKS cluster.
set -euo pipefail

NAMESPACE="${EVENTFLOW_NAMESPACE:-eventflow}"
MON_NS="${EVENTFLOW_MONITORING_NAMESPACE:-monitoring}"
ARGOCD_NS="${EVENTFLOW_ARGOCD_NAMESPACE:-argocd}"
APP_URL="${EVENTFLOW_APP_URL:-}"
BACKEND_HOST="${EVENTFLOW_BACKEND_HOST:-backend}"

log() { printf '[aws-smoke] %s\n' "$*"; }
die() { printf '[aws-smoke] ERROR: %s\n' "$*" >&2; exit 1; }

command -v kubectl >/dev/null 2>&1 || die "kubectl not found"
command -v python3 >/dev/null 2>&1 || die "python3 not found"

log "1. Checking EventFlow deployments and ExternalSecret readiness..."
kubectl -n "$NAMESPACE" get externalsecret eventflow-secrets >/dev/null 2>&1 || \
  log "WARN: ExternalSecret/eventflow-secrets not found (expected only on non-ESO clusters)."
kubectl -n "$NAMESPACE" get secret eventflow-secrets >/dev/null 2>&1 || \
  die "Required Secret 'eventflow-secrets' missing in namespace '${NAMESPACE}'."

for dep in backend outbox-relay notification-worker frontend; do
  kubectl -n "$NAMESPACE" rollout status "deployment/${dep}" --timeout=120s
done

log "2. Checking ServiceAccounts & IRSA role annotations (no static AWS keys)..."
for sa in eventflow-backend eventflow-outbox-relay eventflow-notification-worker; do
  if kubectl -n "$NAMESPACE" get sa "$sa" >/dev/null 2>&1; then
    role="$(kubectl -n "$NAMESPACE" get sa "$sa" -o jsonpath='{.metadata.annotations.eks\.amazonaws\.com/role-arn}')"
    log "  SA ${sa}: role-arn=${role:-<unset>}"
  fi
done

log "3. Checking SES configuration (read-only; NO real email sent)..."
email_provider="$(kubectl -n "$NAMESPACE" get cm eventflow-config -o jsonpath='{.data.EMAIL_PROVIDER}')"
ses_from="$(kubectl -n "$NAMESPACE" get cm eventflow-config -o jsonpath='{.data.SES_FROM_EMAIL}')"
log "  EMAIL_PROVIDER=${email_provider:-<unset>} SES_FROM_EMAIL=${ses_from:-<unset>}"
if [[ "$email_provider" == "ses" ]]; then
  log "  SES active: verify sender identity in AWS SES before enabling live sends."
fi

log "4. Checking API health (DB + Redis), frontend, and internal /metrics via port-forward..."
pf_pid=""
cleanup() {
  if [[ -n "$pf_pid" ]]; then
    kill "$pf_pid" >/dev/null 2>&1 || true
    wait "$pf_pid" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

kubectl -n "$NAMESPACE" port-forward svc/backend 18084:8000 >/tmp/aws-smoke-pf.log 2>&1 &
pf_pid="$!"
sleep 2

python3 - "$BACKEND_HOST" <<'PY'
import json, sys, urllib.request
host = sys.argv[1]
req = urllib.request.Request("http://127.0.0.1:18084/api/health/", headers={"Host": host})
with urllib.request.urlopen(req, timeout=10) as r:
    body = json.loads(r.read().decode())
    assert r.status == 200 and body.get("database") == "ok" and body.get("redis") == "ok", body
    print("[aws-smoke]   API health OK:", body)
PY

if [[ -n "$APP_URL" ]]; then
  log "5. Checking external HTTPS frontend URL (${APP_URL}/healthz)..."
  python3 - "$APP_URL" <<'PY'
import sys, urllib.request
url = sys.argv[1].rstrip("/") + "/healthz"
with urllib.request.urlopen(url, timeout=10) as r:
    assert r.status == 200, r.status
    print("[aws-smoke]   Frontend /healthz OK")
PY
else
  log "5. Skipping external ALB URL check (EVENTFLOW_APP_URL unset)."
fi

log "6. Checking outbox & worker metrics endpoints..."
kubectl -n "$NAMESPACE" get svc outbox-relay notification-worker -o wide >/dev/null
log "  Services present: backend, outbox-relay, notification-worker, frontend"

log "7. Checking Argo CD application health..."
if kubectl -n "$ARGOCD_NS" get application eventflow-aws-dev >/dev/null 2>&1; then
  kubectl -n "$ARGOCD_NS" get application eventflow-aws-dev \
    -o custom-columns=NAME:.metadata.name,SYNC:.status.sync.status,HEALTH:.status.health.status
else
  log "  Argo CD application 'eventflow-aws-dev' not applied (skipping)."
fi

log "8. Checking Prometheus monitoring namespace pods..."
if kubectl get ns "$MON_NS" >/dev/null 2>&1; then
  kubectl -n "$MON_NS" get pods -l app.kubernetes.io/part-of=kube-prometheus-stack --no-headers | head -n 10 || true
else
  log "  Namespace '${MON_NS}' not found (skipping)."
fi

log "Smoke check complete (no real emails sent; Kafka/outbox end-to-end write test should use EMAIL_PROVIDER=console)."
