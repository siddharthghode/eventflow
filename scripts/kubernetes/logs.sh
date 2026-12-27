#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_cmd kubectl

component="${1:-backend}"
tail_lines="${2:-100}"

case "$component" in
  backend|frontend|outbox-relay|notification-worker|redis)
    kctl logs -f "deploy/${component}" --tail="$tail_lines" --all-containers
    ;;
  postgres|kafka)
    kctl logs -f "statefulset/${component}" --tail="$tail_lines"
    ;;
  migrate|kafka-init)
    kctl logs "job/eventflow-${component}" --tail="$tail_lines" --all-containers
    ;;
  *)
    printf 'Usage: %s {backend|frontend|outbox-relay|notification-worker|redis|postgres|kafka|migrate|kafka-init} [tail_lines]\n' "$0" >&2
    exit 2
    ;;
esac
