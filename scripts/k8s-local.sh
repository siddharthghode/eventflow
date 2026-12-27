#!/usr/bin/env bash
set -euo pipefail

CLUSTER_NAME="${EVENTFLOW_KIND_CLUSTER:-eventflow}"
NAMESPACE="eventflow"
CONTEXT="kind-${CLUSTER_NAME}"
NODE_CONTAINER="${CLUSTER_NAME}-control-plane"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
KIND_CONFIG="${REPO_ROOT}/infrastructure/kubernetes/kind-config.yaml"
KUSTOMIZE_DIR="${REPO_ROOT}/infrastructure/kubernetes/base"
SECRET_FILE="${KUSTOMIZE_DIR}/secret.yaml"

BACKEND_IMAGE="eventflow-backend:local"
FRONTEND_IMAGE="eventflow-frontend:local"
BASE_IMAGES=(
  "postgres:16-alpine"
  "redis:7-alpine"
  "apache/kafka:4.4.0"
)
ALL_IMAGES=(
  "$BACKEND_IMAGE"
  "$FRONTEND_IMAGE"
  "${BASE_IMAGES[@]}"
)

log() {
  printf '[k8s-local] %s\n' "$*"
}

die() {
  printf '[k8s-local] ERROR: %s\n' "$*" >&2
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

check_prereqs() {
  require_cmd docker
  require_cmd kind
  require_cmd kubectl
  require_cmd python3

  if ! docker info >/dev/null 2>&1; then
    die "Docker daemon is unavailable or inaccessible to this user."
  fi
}

kctl() {
  kubectl --context "$CONTEXT" -n "$NAMESPACE" "$@"
}

host_platform() {
  case "$(uname -m)" in
    x86_64) printf 'linux/amd64' ;;
    aarch64|arm64) printf 'linux/arm64' ;;
    *) printf 'linux/amd64' ;;
  esac
}

image_ref_in_kind() {
  local image="$1"
  local first_segment="${image%%/*}"
  if [[ "$image" != */* ]]; then
    printf 'docker.io/library/%s' "$image"
  elif [[ "$first_segment" != *.* && "$first_segment" != *:* && "$first_segment" != "localhost" ]]; then
    printf 'docker.io/%s' "$image"
  else
    printf '%s' "$image"
  fi
}

wait_for_api() {
  for _ in $(seq 1 60); do
    if kubectl --context "$CONTEXT" get --raw /readyz >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  die "Kubernetes API server for context '${CONTEXT}' did not become ready in time."
}

ensure_cluster() {
  if grep -Fxq "$CLUSTER_NAME" < <(kind get clusters 2>/dev/null); then
    if docker container inspect "$NODE_CONTAINER" >/dev/null 2>&1; then
      if [[ "$(docker inspect -f '{{.State.Running}}' "$NODE_CONTAINER")" != "true" ]]; then
        log "Starting stopped Kind node container '${NODE_CONTAINER}'..."
        docker start "$NODE_CONTAINER" >/dev/null
      fi
    fi
    log "Using existing Kind cluster '${CLUSTER_NAME}'."
  else
    [[ -f "$KIND_CONFIG" ]] || die "Kind config not found: $KIND_CONFIG"
    log "Creating Kind cluster '${CLUSTER_NAME}'..."
    kind create cluster --name "$CLUSTER_NAME" --config "$KIND_CONFIG"
  fi

  wait_for_api
  kubectl --context "$CONTEXT" wait --for=condition=Ready "node/${NODE_CONTAINER}" --timeout=120s >/dev/null
}

ensure_local_images() {
  local force_build="$1"

  if [[ "$force_build" == "true" ]] || ! docker image inspect "$BACKEND_IMAGE" >/dev/null 2>&1; then
    log "Building ${BACKEND_IMAGE}..."
    docker build -t "$BACKEND_IMAGE" "${REPO_ROOT}/backend"
  fi

  if [[ "$force_build" == "true" ]] || ! docker image inspect "$FRONTEND_IMAGE" >/dev/null 2>&1; then
    log "Building ${FRONTEND_IMAGE}..."
    docker build -t "$FRONTEND_IMAGE" "${REPO_ROOT}/frontend"
  fi

  local image
  for image in "${BASE_IMAGES[@]}"; do
    if ! docker image inspect "$image" >/dev/null 2>&1; then
      log "Pulling ${image}..."
      docker pull "$image"
    fi
  done
}

load_images_into_kind() {
  local force_reload="$1"
  local platform
  platform="$(host_platform)"

  local existing_images
  existing_images="$(docker exec "$NODE_CONTAINER" ctr --namespace=k8s.io images ls -q 2>/dev/null || true)"

  local image ref
  for image in "${ALL_IMAGES[@]}"; do
    ref="$(image_ref_in_kind "$image")"
    local should_load="false"

    if [[ "$force_reload" == "true" && ( "$image" == "$BACKEND_IMAGE" || "$image" == "$FRONTEND_IMAGE" ) ]]; then
      should_load="true"
    elif ! grep -Fxq "$ref" <<< "$existing_images"; then
      should_load="true"
    fi

    if [[ "$should_load" == "false" ]]; then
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
}

ensure_namespace_and_secret() {
  kubectl --context "$CONTEXT" apply -f "${KUSTOMIZE_DIR}/namespace.yaml"

  if kctl get secret eventflow-secrets >/dev/null 2>&1; then
    log "Keeping existing secret 'eventflow-secrets' in namespace '${NAMESPACE}'."
    return 0
  fi

  if [[ -f "$SECRET_FILE" ]]; then
    log "Applying local secret file '${SECRET_FILE}'..."
    kubectl --context "$CONTEXT" apply -f "$SECRET_FILE"
    return 0
  fi

  log "Generating random local secret 'eventflow-secrets'..."
  local django_key pg_pw
  django_key="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
  pg_pw="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"

  kctl create secret generic eventflow-secrets \
    --from-literal=DJANGO_SECRET_KEY="$django_key" \
    --from-literal=DATABASE_PASSWORD="$pg_pw" \
    --from-literal=POSTGRES_PASSWORD="$pg_pw" \
    --dry-run=client -o yaml | kubectl --context "$CONTEXT" apply -f -
}

apply_and_wait() {
  log "Applying Kubernetes manifests from ${KUSTOMIZE_DIR}..."
  kubectl --context "$CONTEXT" apply -k "$KUSTOMIZE_DIR"

  log "Waiting for data stores..."
  kctl rollout status statefulset/postgres --timeout=180s
  kctl rollout status deployment/redis --timeout=120s
  kctl rollout status statefulset/kafka --timeout=180s

  log "Waiting for one-shot setup Jobs..."
  kctl wait --for=condition=complete job/eventflow-migrate --timeout=180s
  kctl wait --for=condition=complete job/eventflow-kafka-init --timeout=180s

  log "Waiting for application deployments..."
  kctl rollout status deployment/backend --timeout=180s
  kctl rollout status deployment/outbox-relay --timeout=180s
  kctl rollout status deployment/notification-worker --timeout=180s
  kctl rollout status deployment/frontend --timeout=120s
}

start_k8s() {
  local force_build="false"
  if [[ "${1:-}" == "--build" ]]; then
    force_build="true"
  elif [[ -n "${1:-}" ]]; then
    die "Unknown option for start: $1 (expected --build)"
  fi

  check_prereqs
  ensure_cluster
  ensure_local_images "$force_build"
  load_images_into_kind "$force_build"
  ensure_namespace_and_secret
  apply_and_wait

  log "EventFlow is running on Kind cluster '${CLUSTER_NAME}' (namespace '${NAMESPACE}')."
  printf '\n'
  kctl get pods,services,pvc,jobs
  printf '\nNext steps:\n'
  printf '  Dashboard + API proxy: %s port-forward\n' "$0"
  printf '  Direct backend docs:   kubectl --context %s port-forward -n %s svc/backend 8000:8000\n' "$CONTEXT" "$NAMESPACE"
}

stop_k8s() {
  require_cmd docker
  if docker container inspect "$NODE_CONTAINER" >/dev/null 2>&1; then
    docker stop "$NODE_CONTAINER" >/dev/null
    log "Stopped Kind node container '${NODE_CONTAINER}'. Cluster state and PVCs are retained."
  else
    log "Kind node container '${NODE_CONTAINER}' does not exist."
  fi
}

status_k8s() {
  require_cmd kind
  require_cmd kubectl
  if ! grep -Fxq "$CLUSTER_NAME" < <(kind get clusters 2>/dev/null); then
    log "Kind cluster '${CLUSTER_NAME}' does not exist."
    return 0
  fi

  if docker container inspect "$NODE_CONTAINER" >/dev/null 2>&1; then
    docker ps --all --filter "name=^/${NODE_CONTAINER}$" \
      --format 'table {{.Names}}\t{{.Status}}\t{{.Image}}'
    if [[ "$(docker inspect -f '{{.State.Running}}' "$NODE_CONTAINER")" != "true" ]]; then
      log "Cluster is stopped. Run '$0 start' to resume."
      return 0
    fi
  fi

  printf '\n'
  kctl get pods,services,pvc,jobs
}

port_forward() {
  require_cmd kubectl
  local port="${1:-8080}"
  log "Forwarding http://127.0.0.1:${port} -> svc/frontend:8080 (Ctrl-C to stop)..."
  kctl port-forward svc/frontend "${port}:8080"
}

delete_k8s() {
  require_cmd kind
  if grep -Fxq "$CLUSTER_NAME" < <(kind get clusters 2>/dev/null); then
    log "Deleting Kind cluster '${CLUSTER_NAME}' and all its PVCs..."
    kind delete cluster --name "$CLUSTER_NAME"
  else
    log "Kind cluster '${CLUSTER_NAME}' does not exist."
  fi
}

case "${1:-}" in
  start)
    shift
    start_k8s "${1:-}"
    ;;
  stop) stop_k8s ;;
  status) status_k8s ;;
  port-forward)
    shift
    port_forward "${1:-8080}"
    ;;
  delete) delete_k8s ;;
  *)
    printf 'Usage: %s {start [--build]|stop|status|port-forward [port]|delete}\n' "$0" >&2
    exit 2
    ;;
esac
