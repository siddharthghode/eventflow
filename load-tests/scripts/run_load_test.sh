#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOADTEST_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${LOADTEST_DIR}/.." && pwd)"
# shellcheck source=/dev/null
source "${REPO_ROOT}/scripts/lib/common.sh"

LOCUST_BIN="${LOADTEST_DIR}/.venv/bin/locust"
RESULTS_DIR="${LOADTEST_DIR}/results"
TENANTS_FILE="${EVENTFLOW_LOADTEST_TENANTS_FILE:-${RESULTS_DIR}/test-tenants.json}"

LEVEL="${1:-smoke}"
TAGS="${LOADTEST_TAGS:-}"
AUTH_MODE="${LOADTEST_AUTH_MODE:-jwt}"
TARGET_SVC="${LOADTEST_TARGET_SVC:-frontend}"
LOCAL_PORT="${LOADTEST_PORT:-18080}"
ALLOW_STRESS="${ALLOW_STRESS_TEST:-false}"

case "${LEVEL}" in
  smoke)
    USERS="${LOADTEST_USERS:-10}"
    SPAWN_RATE="${LOADTEST_SPAWN_RATE:-2}"
    DURATION="${LOADTEST_DURATION:-30s}"
    TENANT_COUNT="${LOADTEST_TENANT_COUNT:-2}"
    ;;
  moderate)
    USERS="${LOADTEST_USERS:-30}"
    SPAWN_RATE="${LOADTEST_SPAWN_RATE:-5}"
    DURATION="${LOADTEST_DURATION:-60s}"
    TENANT_COUNT="${LOADTEST_TENANT_COUNT:-4}"
    ;;
  stress)
    if [[ "${ALLOW_STRESS}" != "true" ]]; then
      die "Stress level (100 users) can saturate local Kind resources. Re-run with ALLOW_STRESS_TEST=true if intended."
    fi
    USERS="${LOADTEST_USERS:-100}"
    SPAWN_RATE="${LOADTEST_SPAWN_RATE:-10}"
    DURATION="${LOADTEST_DURATION:-60s}"
    TENANT_COUNT="${LOADTEST_TENANT_COUNT:-6}"
    ;;
  *)
    die "Usage: $0 [smoke|moderate|stress]"
    ;;
esac

[[ -x "${LOCUST_BIN}" ]] || die "Locust not installed. Run ./load-tests/scripts/setup.sh first."
mkdir -p "${RESULTS_DIR}"

pf_pid=""
cleanup() {
  if [[ -n "${pf_pid}" ]]; then
    kill "${pf_pid}" >/dev/null 2>&1 || true
    wait "${pf_pid}" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

BASE_URL="${EVENTFLOW_HOST:-}"
if [[ -z "${BASE_URL}" ]]; then
  require_cmd kubectl
  if [[ "${TARGET_SVC}" == "backend" ]]; then
    SVC_PORT=8000
    HEALTH_PATH="/api/health/"
  else
    SVC_PORT=8080
    HEALTH_PATH="/healthz"
  fi
  BASE_URL="http://127.0.0.1:${LOCAL_PORT}"
  log "Opening temporary port-forward ${BASE_URL} -> svc/${TARGET_SVC}:${SVC_PORT}..."
  kctl port-forward "svc/${TARGET_SVC}" "${LOCAL_PORT}:${SVC_PORT}" >/tmp/eventflow-loadtest-pf.log 2>&1 &
  pf_pid="$!"
  for _ in $(seq 1 30); do
    if python3 -c "import urllib.request; urllib.request.urlopen('${BASE_URL}${HEALTH_PATH}', timeout=2)" >/dev/null 2>&1; then
      break
    fi
    sleep 0.5
  done
fi

if [[ "${TAGS}" != "health" ]] && [[ ! -f "${TENANTS_FILE}" ]] && [[ -z "${EVENTFLOW_API_KEY:-}" ]]; then
  log "Provisioning ${TENANT_COUNT} isolated load-test tenant(s) into ${TENANTS_FILE}..."
  python3 "${SCRIPT_DIR}/provision_test_data.py" --host "${BASE_URL}" --tenants "${TENANT_COUNT}" --output "${TENANTS_FILE}"
fi

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
PREFIX="${RESULTS_DIR}/${STAMP}-${LEVEL}-${AUTH_MODE}"
if [[ -n "${TAGS}" ]]; then
  PREFIX="${PREFIX}-$(echo "${TAGS}" | tr ', ' '--')"
fi

log "Running Locust (${LEVEL}): host=${BASE_URL} users=${USERS} spawn_rate=${SPAWN_RATE} duration=${DURATION} auth=${AUTH_MODE} tags=${TAGS:-all}"

cmd=(
  "${LOCUST_BIN}"
  -f "${LOADTEST_DIR}/locustfile.py"
  --host "${BASE_URL}"
  --headless
  -u "${USERS}"
  -r "${SPAWN_RATE}"
  -t "${DURATION}"
  --csv "${PREFIX}"
  --html "${PREFIX}.html"
  --only-summary
)
if [[ -n "${TAGS}" ]]; then
  # Filter user classes alongside --tags so Locust 2.48 does not spawn users with 0 matching tasks.
  # User classes MUST come before --tags because --tags is variadic (nargs='*').
  user_classes=()
  for t in ${TAGS}; do
    case "${t}" in
      health) user_classes+=("HealthUser") ;;
      api) user_classes+=("AuthenticatedApiUser") ;;
      notifications|idempotency) user_classes+=("NotificationFlowUser") ;;
      status) user_classes+=("AuthenticatedApiUser" "NotificationFlowUser") ;;
    esac
  done
  if (( ${#user_classes[@]} > 0 )); then
    mapfile -t unique_classes < <(printf '%s\n' "${user_classes[@]}" | sort -u)
    cmd+=("${unique_classes[@]}")
  fi
  # shellcheck disable=SC2206
  cmd+=(--tags ${TAGS})
fi

EVENTFLOW_LOADTEST_TENANTS_FILE="${TENANTS_FILE}" \
LOADTEST_AUTH_MODE="${AUTH_MODE}" \
LOADTEST_ALLOW_429="${LOADTEST_ALLOW_429:-true}" \
"${cmd[@]}"

log "Results saved to ${PREFIX}_stats.csv and ${PREFIX}.html"
