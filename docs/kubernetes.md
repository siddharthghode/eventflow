# Kubernetes and Kind Guide

This guide explains how EventFlow runs on a local **Kind** (Kubernetes IN Docker) cluster using plain YAML manifests organized with Kustomize under [infrastructure/kubernetes/](../infrastructure/kubernetes/).

## Core Kubernetes concepts (mapped to EventFlow)

- **Cluster:** A set of machines running Kubernetes. Locally, Kind runs a single-node cluster inside a Docker container named `eventflow-control-plane`.
- **Node:** A worker or control-plane machine in the cluster that runs Pods.
- **Pod:** The smallest deployable unit in Kubernetes, wrapping one or more containers that share network and storage.
- **Pod vs. Container:** A container runs a single process (e.g., Gunicorn or Nginx). A Pod wraps it and may also include `initContainers` (e.g., `backend` waits for PostgreSQL schema + Redis before starting Gunicorn).
- **Namespace:** A virtual boundary isolating resources (`eventflow`) from system workloads (`kube-system`).
- **Deployment vs. StatefulSet:**
  - `Deployment` is for stateless or interchangeable workloads (`backend`, `frontend`, `outbox-relay`, `notification-worker`, and ephemeral `redis`). Pod names are randomized and replaceable.
  - `StatefulSet` gives stable network identity (`postgres-0`, `kafka-0`) and dedicated PersistentVolumeClaims (`postgres-data-postgres-0`, `kafka-data-kafka-0`) so data stays attached across restarts.
- **Service and DNS:** A `ClusterIP` Service assigns a stable virtual IP and DNS name inside the namespace (`postgres:5432`, `redis:6379`, `kafka:9092`, `backend:8000`, `frontend:8080`). Background workers (`outbox-relay`, `notification-worker`) don't accept incoming connections, so they intentionally have no Service.
- **ConfigMap vs. Secret:** `eventflow-config` stores non-sensitive settings (`KAFKA_BOOTSTRAP_SERVERS=kafka:9092`, `EMAIL_PROVIDER=console`). `eventflow-secrets` stores sensitive values (`DJANGO_SECRET_KEY`, `DATABASE_PASSWORD`, `POSTGRES_PASSWORD`). Real `secret.yaml` files are ignored by Git.
- **PVC (PersistentVolumeClaim) & PersistentVolume:** A PVC requests durable storage (`1Gi`, `ReadWriteOnce`). Kind's default `local-path` StorageClass (`standard`) automatically provisions a volume that survives Pod deletion and recreation.
- **Job:** A one-shot workload that runs to completion (`eventflow-migrate`, `eventflow-kafka-init`), preventing multiple app Pods from racing migrations or topic creation.
- **Readiness vs. Liveness Probes:**
  - **Readiness** asks "should this Pod receive traffic?" (e.g., `backend` checks `GET /api/health/` with `Host: backend`).
  - **Liveness** asks "is this Pod stuck and in need of a restart?" Background workers have no HTTP port, so they check PID 1's `/proc/1/cmdline` — deep throughput/lag monitoring arrives in Phase 12 (Prometheus/Grafana).
- **Requests vs. Limits:** Requests reserve guaranteed CPU/memory for scheduling; limits cap burst usage so one container cannot starve the node.
- **Replica scaling:** Changing `replicas` creates/removes interchangeable Pods (`backend`, `notification-worker`). Automated HPA and KEDA scaling are implemented in the Phase 9 Helm chart under `infrastructure/helm/eventflow/`.
- **Self-healing:** When a Pod crashes or is deleted, its Deployment or StatefulSet controller automatically creates a replacement and reattaches its PVC.

## Manifest layout

```text
infrastructure/kubernetes/
├── kind-config.yaml               # Single control-plane Kind cluster definition
└── base/
    ├── kustomization.yaml         # Renders and applies all base manifests
    ├── namespace.yaml             # eventflow namespace
    ├── configmap.yaml             # Non-sensitive application settings
    ├── secret.example.yaml        # Template ONLY (never commit real secret.yaml)
    ├── postgres.yaml              # StatefulSet + 1Gi PVC + ClusterIP Service
    ├── redis.yaml                 # Ephemeral Deployment + ClusterIP Service
    ├── kafka.yaml                 # KRaft StatefulSet + 1Gi PVC + ClusterIP Service
    ├── kafka-init-job.yaml        # Job: idempotently creates notification.events
    ├── migration-job.yaml         # Job: waits for Postgres, runs Django migrations
    ├── backend.yaml               # Deployment + ClusterIP Service (Gunicorn)
    ├── outbox-relay.yaml          # Deployment (no Service)
    ├── notification-worker.yaml   # Deployment (no Service)
    └── frontend.yaml              # Nginx ConfigMap + Deployment + ClusterIP Service
```

### Why `frontend.yaml` mounts its own Nginx ConfigMap

`eventflow-frontend:local` ships with Docker's embedded DNS resolver (`127.0.0.11`). Kubernetes uses CoreDNS and stable Service ClusterIPs instead, so `frontend-nginx-config` overrides `/etc/nginx/conf.d/default.conf` with `proxy_pass http://backend:8000;` — reusing the exact same Docker image without rebuilding it.

### Why `backend.yaml` probes set `Host: backend`

Kubelet sends the Pod IP (`10.244.0.x`) as the HTTP `Host` header. Django rejects unknown hosts with `400 Bad Request`, so setting `httpHeaders: [{ name: Host, value: backend }]` on `readinessProbe` and `livenessProbe` passes strict `DJANGO_ALLOWED_HOSTS` without weakening it to `["*"]`.

## Quick start script

To automate cluster creation/resume, local image loading (with automatic `containerd` fallback on multi-arch manifest errors), random local Secret generation, Kustomize deployment, and readiness checks:

```bash
./scripts/k8s-local.sh start          # Create/resume Kind, load images, deploy, wait until ready
./scripts/k8s-local.sh start --build  # Also rebuild and reload backend/frontend images
./scripts/k8s-local.sh status         # Show cluster container and namespace resources
./scripts/k8s-local.sh port-forward   # Forward http://127.0.0.1:8080 -> svc/frontend:8080
./scripts/k8s-local.sh stop           # Stop the Kind node container (keeps PVCs and state)
./scripts/k8s-local.sh delete         # Delete the Kind cluster and its PVCs
```

## Step-by-step deployment

### 1. Create the Kind cluster

```bash
kind create cluster --name eventflow --config infrastructure/kubernetes/kind-config.yaml
kubectl cluster-info --context kind-eventflow
```

### 2. Load local Docker images into Kind

```bash
kind load docker-image eventflow-backend:local --name eventflow
kind load docker-image eventflow-frontend:local --name eventflow
kind load docker-image postgres:16-alpine --name eventflow
kind load docker-image redis:7-alpine --name eventflow
kind load docker-image apache/kafka:4.4.0 --name eventflow
```

> **Arch/Docker `containerd-snapshotter` note:** If `kind load docker-image` fails on a multi-arch manifest-list image with `content digest ... not found`, import the `linux/amd64` variant directly into Kind's containerd:
> ```bash
> docker save postgres:16-alpine | docker exec -i eventflow-control-plane \
>   ctr --namespace=k8s.io images import --platform linux/amd64 -
> ```

### 3. Create the local Secret

Create the namespace and generate a random local secret (or copy `secret.example.yaml` to the Git-ignored `secret.yaml` and edit values):

```bash
kubectl apply -f infrastructure/kubernetes/base/namespace.yaml

DJANGO_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
PG_PW=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')

kubectl create secret generic eventflow-secrets -n eventflow \
  --from-literal=DJANGO_SECRET_KEY="$DJANGO_KEY" \
  --from-literal=DATABASE_PASSWORD="$PG_PW" \
  --from-literal=POSTGRES_PASSWORD="$PG_PW" \
  --dry-run=client -o yaml | kubectl apply -f -
```

### 4. Apply all manifests

```bash
kubectl apply -k infrastructure/kubernetes/base

kubectl get pods -n eventflow
kubectl get services -n eventflow
kubectl get pvc -n eventflow
kubectl get jobs -n eventflow
```

### 5. Access the application locally

```bash
# React dashboard + /api/ proxy (recommended)
kubectl port-forward -n eventflow svc/frontend 8080:8080
# Open http://127.0.0.1:8080

# Optional: direct Django API / Swagger UI
kubectl port-forward -n eventflow svc/backend 8000:8000
# Open http://127.0.0.1:8000/api/docs/
```

## Rerunning migrations for future deployments

Kubernetes `Job` objects are immutable. When deploying a new schema migration:

```bash
kubectl delete job eventflow-migrate -n eventflow --ignore-not-found
kubectl apply -f infrastructure/kubernetes/base/migration-job.yaml
kubectl wait -n eventflow --for=condition=complete job/eventflow-migrate --timeout=180s
```

## Useful `kubectl` commands for beginners

```bash
# Watch Pods live
kubectl get pods -n eventflow -w

# Inspect events / probe failures for a Pod
kubectl describe pod -n eventflow <pod-name>

# View logs
kubectl logs -n eventflow deploy/backend --tail=50
kubectl logs -n eventflow deploy/outbox-relay -f
kubectl logs -n eventflow deploy/notification-worker -f

# Run a Django management command inside the backend Pod
kubectl exec -n eventflow deploy/backend -- python manage.py manage_outbox --status published

# Inspect Kafka topic and consumer group lag
kubectl exec -n eventflow statefulset/kafka -- /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka:9092 --describe --topic notification.events
kubectl exec -n eventflow statefulset/kafka -- /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka:9092 --describe --group eventflow-notification-workers

# Trigger self-healing by deleting a Pod (controller recreates it automatically)
kubectl delete pod -n eventflow -l app=notification-worker

# Delete the Kind cluster when finished (does NOT touch Docker Compose volumes)
kind delete cluster --name eventflow
```

## Known limitations

- Single control-plane Kind node, single-replica PostgreSQL, and single-node KRaft Kafka (`replication-factor=1`) — no high availability or cross-node failover.
- Local `EMAIL_PROVIDER=console` only; no real SES credentials or AWS resources.
- No Ingress controller, Argo CD, or Prometheus/Grafana monitoring yet (Phases 10–12). Helm packaging and HPA/KEDA autoscaling are now implemented in Phase 9 (`infrastructure/helm/eventflow/`); these Kustomize manifests remain available as a fallback.
- Worker liveness probes verify process presence only (`/proc/1/cmdline`), not consumer lag or database connectivity.
