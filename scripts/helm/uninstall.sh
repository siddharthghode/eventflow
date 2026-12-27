#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd helm
require_cmd kubectl

confirm_destructive "Uninstall Helm release '${RELEASE_NAME}' from namespace '${NAMESPACE}'? (PVCs and Secrets are retained.)"
helm --kube-context "$CONTEXT" uninstall "$RELEASE_NAME" -n "$NAMESPACE"
log "Uninstalled release '${RELEASE_NAME}'. StatefulSet PVCs remain intact:"
kctl get pvc 2>/dev/null || true
