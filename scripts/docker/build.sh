#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_docker

log "Building ${BACKEND_IMAGE}..."
docker build -t "$BACKEND_IMAGE" "${REPO_ROOT}/backend"

log "Building ${FRONTEND_IMAGE}..."
docker build -t "$FRONTEND_IMAGE" "${REPO_ROOT}/frontend"

log "Built local application images successfully."
