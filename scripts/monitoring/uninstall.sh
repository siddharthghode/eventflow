#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl
require_cmd helm
MON_NS="${EVENTFLOW_MONITORING_NAMESPACE:-monitoring}"

confirm_destructive "Uninstall monitoring stack from namespace '${MON_NS}'? (Monitoring PVCs are retained; EventFlow data is untouched.)"

kubectl --context "$CONTEXT" delete -k "${REPO_ROOT}/monitoring" --ignore-not-found=true || true

for release in kafka-exporter alloy loki kps; do
  if helm --kube-context "$CONTEXT" -n "$MON_NS" status "$release" >/dev/null 2>&1; then
    log "Uninstalling Helm release '${release}'..."
    helm --kube-context "$CONTEXT" -n "$MON_NS" uninstall "$release"
  fi
done

log "Monitoring releases removed. PVCs in '${MON_NS}' (if any) were retained; EventFlow namespace was untouched."
