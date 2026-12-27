#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl
require_cmd python3

LOCAL_PORT="${SMOKE_TEST_PORT:-18080}"
BASE_URL="http://127.0.0.1:${LOCAL_PORT}"
TIMEOUT_SECONDS="${SMOKE_TEST_TIMEOUT:-60}"

pf_pid=""
cleanup() {
  if [[ -n "$pf_pid" ]]; then
    kill "$pf_pid" >/dev/null 2>&1 || true
    wait "$pf_pid" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

log "Opening temporary port-forward ${BASE_URL} -> svc/frontend:8080..."
kctl port-forward svc/frontend "${LOCAL_PORT}:8080" >/tmp/eventflow-smoke-pf.log 2>&1 &
pf_pid="$!"

for _ in $(seq 1 30); do
  if python3 -c "import urllib.request; urllib.request.urlopen('${BASE_URL}/healthz', timeout=2)" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

python3 - "$BASE_URL" "$TIMEOUT_SECONDS" <<'PY'
import json
import secrets
import sys
import time
import urllib.error
import urllib.request

base_url = sys.argv[1]
timeout = int(sys.argv[2])

def req(method, path, body=None, headers=None):
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(f"{base_url}{path}", data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(r, timeout=10) as resp:
        raw = resp.read().decode()
        return resp.status, json.loads(raw) if raw.startswith("{") or raw.startswith("[") else raw

# 1. Health & SPA fallback
status, body = req("GET", "/healthz")
assert status == 200, f"/healthz returned {status}"
status, health = req("GET", "/api/health/")
assert status == 200 and health.get("database") == "ok" and health.get("redis") == "ok", f"bad health: {health}"
status, _ = req("GET", "/notifications")
assert status == 200, f"SPA fallback returned {status}"

# 2. Register user -> JWT -> tenant -> API key
suffix = secrets.token_hex(4)
username = f"smoke_{suffix}"
password = f"Smoke!{secrets.token_urlsafe(12)}"
status, _ = req("POST", "/api/auth/register/", {
    "username": username,
    "email": f"{username}@example.test",
    "password": password,
})
assert status == 201, f"register failed: {status}"

status, tokens = req("POST", "/api/auth/token/", {"username": username, "password": password})
assert status == 200, f"token failed: {status}"
jwt_headers = {"Authorization": f"Bearer {tokens['access']}"}

status, tenant = req("POST", "/api/tenants/", {"name": f"Smoke Tenant {suffix}"}, headers=jwt_headers)
assert status == 201, f"tenant failed: {status}"
tenant_id = tenant["id"]

status, key_resp = req("POST", f"/api/tenants/{tenant_id}/api-keys/", {"name": "smoke-key"}, headers=jwt_headers)
assert status == 201, f"api-key failed: {status}"
api_key = key_resp["key"]

# 3. Create notification via API key
idem = f"smoke-{suffix}"
status, notif = req(
    "POST",
    "/api/notifications/",
    {
        "recipient": f"recipient-{suffix}@example.test",
        "subject": "EventFlow Smoke Test",
        "message": "End-to-end verification (console provider).",
    },
    headers={"X-API-Key": api_key, "Idempotency-Key": idem},
)
assert status == 201, f"create notification failed: {status}"
notif_id = notif["id"]
print(f"[smoke-test] Created notification {notif_id} (initial status={notif['status']})")

# 4. Poll until delivered via outbox -> Kafka -> worker
deadline = time.time() + timeout
final_status = None
while time.time() < deadline:
    status, current = req("GET", f"/api/notifications/{notif_id}/", headers={"X-API-Key": api_key})
    final_status = current["status"]
    if final_status == "delivered":
        break
    if final_status == "failed":
        raise RuntimeError(f"Notification {notif_id} failed: {current}")
    time.sleep(1)

assert final_status == "delivered", f"Timed out waiting for delivered (last={final_status})"
status, summary = req("GET", "/api/notifications/summary/", headers={"X-API-Key": api_key})
assert status == 200 and summary.get("delivered", 0) >= 1, f"unexpected summary: {summary}"
print(f"[smoke-test] PASS: notification {notif_id} delivered; summary={summary}")
PY
