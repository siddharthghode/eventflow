#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl

target="${1:-frontend}"
case "$target" in
  frontend)
    port="${2:-8080}"
    log "Forwarding http://127.0.0.1:${port} -> svc/frontend:8080 (Ctrl-C to stop)..."
    kctl port-forward svc/frontend "${port}:8080"
    ;;
  backend)
    port="${2:-8000}"
    log "Forwarding http://127.0.0.1:${port} -> svc/backend:8000 (Ctrl-C to stop)..."
    kctl port-forward svc/backend "${port}:8000"
    ;;
  *)
    printf 'Usage: %s {frontend|backend} [local_port]\n' "$0" >&2
    exit 2
    ;;
esac
