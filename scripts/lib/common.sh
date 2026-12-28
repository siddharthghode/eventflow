#!/usr/bin/env bash
# Shared helper functions for EventFlow scripts.
# Variables below are consumed by caller scripts that source this file.
# shellcheck disable=SC2034

CLUSTER_NAME="${EVENTFLOW_KIND_CLUSTER:-eventflow}"
NAMESPACE="${EVENTFLOW_NAMESPACE:-eventflow}"
RELEASE_NAME="${EVENTFLOW_HELM_RELEASE:-eventflow}"
CONTEXT="${EVENTFLOW_KUBE_CONTEXT:-kind-${CLUSTER_NAME}}"
NODE_CONTAINER="${CLUSTER_NAME}-control-plane"

COMMON_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${COMMON_DIR}/../.." && pwd)"

KIND_CONFIG="${REPO_ROOT}/infrastructure/kubernetes/kind-config.yaml"
KUSTOMIZE_DIR="${REPO_ROOT}/infrastructure/kubernetes/base"
HELM_CHART_DIR="${REPO_ROOT}/infrastructure/helm/eventflow"
HELM_VALUES_LOCAL="${HELM_CHART_DIR}/values-local.yaml"
SECRET_FILE="${KUSTOMIZE_DIR}/secret.yaml"

BACKEND_IMAGE="${EVENTFLOW_BACKEND_IMAGE:-eventflow-backend:local}"
FRONTEND_IMAGE="${EVENTFLOW_FRONTEND_IMAGE:-eventflow-frontend:local}"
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
  printf '[eventflow] %s\n' "$*"
}

die() {
  printf '[eventflow] ERROR: %s\n' "$*" >&2
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

require_docker() {
  require_cmd docker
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

ensure_namespace_and_secret() {
  kubectl --context "$CONTEXT" create namespace "$NAMESPACE" --dry-run=client -o yaml | \
    kubectl --context "$CONTEXT" apply -f -

  if kctl get secret eventflow-secrets >/dev/null 2>&1; then
    log "Keeping existing secret 'eventflow-secrets' in namespace '${NAMESPACE}'."
    return 0
  fi

  if [[ -f "$SECRET_FILE" ]]; then
    log "Applying local secret file '${SECRET_FILE}'..."
    kubectl --context "$CONTEXT" apply -n "$NAMESPACE" -f "$SECRET_FILE"
    return 0
  fi

  require_cmd python3
  log "Generating random local secret 'eventflow-secrets' in namespace '${NAMESPACE}'..."
  local django_key pg_pw
  django_key="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
  pg_pw="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"

  kctl create secret generic eventflow-secrets \
    --from-literal=DJANGO_SECRET_KEY="$django_key" \
    --from-literal=DATABASE_PASSWORD="$pg_pw" \
    --from-literal=POSTGRES_PASSWORD="$pg_pw" \
    --dry-run=client -o yaml | kubectl --context "$CONTEXT" apply -f -
}

wait_for_workloads() {
  log "Waiting for data stores..."
  kctl rollout status statefulset/postgres --timeout=180s
  kctl rollout status deployment/redis --timeout=120s
  kctl rollout status statefulset/kafka --timeout=180s

  log "Waiting for setup Jobs (if present)..."
  if kctl get job eventflow-migrate >/dev/null 2>&1; then
    kctl wait --for=condition=complete job/eventflow-migrate --timeout=180s
  fi
  if kctl get job eventflow-kafka-init >/dev/null 2>&1; then
    kctl wait --for=condition=complete job/eventflow-kafka-init --timeout=180s
  fi

  log "Waiting for application deployments..."
  kctl rollout status deployment/backend --timeout=180s
  kctl rollout status deployment/outbox-relay --timeout=180s
  kctl rollout status deployment/notification-worker --timeout=180s
  kctl rollout status deployment/frontend --timeout=120s
}

confirm_destructive() {
  local prompt="$1"
  if [[ "${EVENTFLOW_YES:-false}" == "true" ]]; then
    return 0
  fi
  if [[ ! -t 0 ]]; then
    die "Destructive action aborted in non-interactive shell. Re-run interactively or set EVENTFLOW_YES=true."
  fi
  local answer
  printf '%s [y/N]: ' "$prompt"
  read -r answer
  [[ "$answer" == "y" || "$answer" == "Y" || "$answer" == "yes" ]] || die "Aborted by user."
}
