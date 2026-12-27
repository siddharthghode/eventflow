#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/common.sh"

require_docker
require_cmd kind

force_reload="false"
if [[ "${1:-}" == "--force" ]]; then
  force_reload="true"
elif [[ -n "${1:-}" ]]; then
  die "Unknown option: $1 (expected --force)"
fi

grep -Fxq "$CLUSTER_NAME" < <(kind get clusters 2>/dev/null) \
  || die "Kind cluster '${CLUSTER_NAME}' does not exist. Run ./scripts/cluster/create.sh first."

platform="$(host_platform)"
existing_images="$(docker exec "$NODE_CONTAINER" ctr --namespace=k8s.io images ls -q 2>/dev/null || true)"

for image in "${ALL_IMAGES[@]}"; do
  if ! docker image inspect "$image" >/dev/null 2>&1; then
    case "$image" in
      "$BACKEND_IMAGE"|"$FRONTEND_IMAGE")
        die "Local image '${image}' not found. Run ./scripts/docker/build.sh first."
        ;;
      *)
        log "Pulling ${image}..."
        docker pull "$image"
        ;;
    esac
  fi

  ref="$(image_ref_in_kind "$image")"
  if [[ "$force_reload" != "true" ]] && grep -Fxq "$ref" <<< "$existing_images"; then
    log "Image already loaded in Kind: ${image}"
    continue
  fi

  log "Loading ${image} into Kind cluster '${CLUSTER_NAME}'..."
  if ! kind load docker-image "$image" --name "$CLUSTER_NAME"; then
    log "kind load failed for ${image}; falling back to containerd import (${platform})..."
    docker save "$image" | docker exec -i "$NODE_CONTAINER" \
      ctr --namespace=k8s.io images import --platform "$platform" - >/dev/null
  fi
done
