#!/usr/bin/env bash
set -euo pipefail

# CI/CD post-deployment smoke test wrapper for EventFlow.
# Verifies Helm release status, migration/kafka-init Jobs, workload readiness,
# deployed commit stamp, and runs the full end-to-end console-provider smoke test.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/../lib/common.sh"

require_cmd kubectl
require_cmd helm
require_cmd python3

log "Checking Helm release '${RELEASE_NAME}' in namespace '${NAMESPACE}'..."
helm --kube-context "$CONTEXT" status "$RELEASE_NAME" -n "$NAMESPACE" >/dev/null

deployed_commit="$(kctl get configmap eventflow-config -o jsonpath='{.data.EVENTFLOW_DEPLOYED_COMMIT}' 2>/dev/null || echo 'unknown')"
log "ConfigMap EVENTFLOW_DEPLOYED_COMMIT=${deployed_commit}"

wait_for_workloads

log "Running end-to-end HTTP + outbox + Kafka + worker smoke test (EMAIL_PROVIDER=console)..."
"${SCRIPT_DIR}/../test/smoke-test.sh"
