# Development Progress

## Current position

- **Current phase:** Phase 8 — Local Kubernetes deployment on Kind.
- **Last verified completed phases:** Phases 0–7 completed and committed (`22875f5` for Phase 7).
- **Phase 8 status:** Implemented and verified on a live local Kind cluster (`eventflow`, `kind v0.33.0`, `kindest/node:v1.37.0`). Full E2E pipeline, self-healing on Pod deletion, and PVC persistence passed. Ready for developer review.
- **Git:** No commit or push was made for Phase 8.

## Phase 8 implementation

- Added `infrastructure/kubernetes/kind-config.yaml` (single control-plane node).
- Added plain Kubernetes YAML manifests under `infrastructure/kubernetes/base/` (applied via Kustomize):
  - `namespace.yaml` (`eventflow` namespace).
  - `configmap.yaml` (`eventflow-config`: non-sensitive Django, DB, Redis, Kafka, outbox, email, and worker settings).
  - `secret.example.yaml` (template only; excluded from `kustomization.yaml`; real `infrastructure/kubernetes/**/secret.yaml` files are Git-ignored).
  - `postgres.yaml` (`StatefulSet` + `1Gi` `ReadWriteOnce` PVC + `ClusterIP` Service `postgres:5432`, `PGDATA=/var/lib/postgresql/data/pgdata`).
  - `redis.yaml` (ephemeral `Deployment` + `ClusterIP` Service `redis:6379`, `--save "" --appendonly no`, non-root UID `999`).
  - `kafka.yaml` (single-node KRaft `StatefulSet` + `1Gi` `ReadWriteOnce` PVC + `ClusterIP` Service `kafka:9092`, non-root UID `1000` with `fsGroup: 1000`, `KAFKA_LOG_DIRS=/var/lib/kafka/data/kraft-logs`).
  - `kafka-init-job.yaml` (Job `eventflow-kafka-init`, waits for `kafka:9092` then creates `notification.events` with 3 partitions idempotently).
  - `migration-job.yaml` (Job `eventflow-migrate`, waits for PostgreSQL then runs `python manage.py migrate --noinput`).
  - `backend.yaml` (Deployment + `ClusterIP` Service `backend:8000`, `wait-for-dependencies` initContainer, HTTP probes with `Host: backend` to preserve strict `DJANGO_ALLOWED_HOSTS`).
  - `outbox-relay.yaml` (Deployment with `wait-for-dependencies` initContainer, process liveness probe on `/proc/1/cmdline`, no Service).
  - `notification-worker.yaml` (Deployment with 1 replica, `wait-for-dependencies` initContainer, process liveness probe on `/proc/1/cmdline`, no Service).
  - `frontend.yaml` (`frontend-nginx-config` ConfigMap overriding Docker's `127.0.0.11` resolver with `proxy_pass http://backend:8000;` + Deployment + `ClusterIP` Service `frontend:8080`, non-root UID `101`).
  - `kustomization.yaml`.
- Added `infrastructure/kubernetes/**/secret.yaml` to `.gitignore`.
- Added beginner-friendly `docs/kubernetes.md`; updated `README.md`, `docs/architecture.md`, and `AGENTS.md`.

## Verification results

- `kubectl kustomize infrastructure/kubernetes/base`: rendered cleanly.
- Kind cluster `eventflow` created with `kind v0.33.0` (`kindest/node:v1.37.0`).
- Loaded local images into Kind (`eventflow-backend:local` and `eventflow-frontend:local` via `kind load docker-image`; `postgres:16-alpine`, `redis:7-alpine`, and `apache/kafka:4.4.0` imported via `ctr --namespace=k8s.io images import --platform linux/amd64 -` due to Docker's multi-arch `containerd-snapshotter` digest check).
- Created random local `eventflow-secrets` via `kubectl create secret generic`.
- `kubectl apply -k infrastructure/kubernetes/base`:
  - `job.batch/eventflow-migrate`: `Complete 1/1` (`19s`).
  - `job.batch/eventflow-kafka-init`: `Complete 1/1` (`52s`).
  - PVCs `postgres-data-postgres-0` and `kafka-data-kafka-0`: both `Bound` (`1Gi`, `RWO`, StorageClass `standard`).
  - All 7 long-running Pods (`postgres-0`, `kafka-0`, `redis`, `backend`, `outbox-relay`, `notification-worker`, `frontend`): `1/1 Running` (`0` restarts after probe `Host: backend` fix).
- End-to-end test via `kubectl port-forward -n eventflow svc/frontend 18080:8080`:
  - `/healthz` → `ok`, `/api/health/` → `{"status": "ok", "database": "ok", "redis": "ok"}`, `/notifications` SPA fallback → HTTP `200`.
  - Registered user → JWT → tenant → API key → created notification `7318aae0-15d7-4aac-bf0f-e8aac02ff9cd` (`pending`) → outbox `821414ac-3d98-4323-8841-ad72d8d61f90` (`published`, `attempts=1`) → Kafka → worker → `NotificationDelivery` (`delivered`, `console-8288d18d-237c-46a3-87c1-d249d85da3ec`, `attempts=1`) → `Notification.status == "delivered"`, summary `delivered=1`.
- Self-healing & PVC persistence test: deleted `postgres-0`, `kafka-0`, and `notification-worker`; Kubernetes recreated all three cleanly (`1/1 Running`, `0` restarts). Database counts (`1` notification, `1` published outbox, `1` delivered record) and Kafka consumer group offset (`partition 0: CURRENT-OFFSET=1, LOG-END-OFFSET=1, LAG=0`) persisted intact.
- Issue caught and fixed during deployment: kubelet HTTP probes send the Pod IP as `Host`, causing Django `400 DisallowedHost`; added `httpHeaders: [{ name: Host, value: backend }]` to `backend.yaml` probes rather than weakening `DJANGO_ALLOWED_HOSTS`.
- Existing Docker Compose volumes (`eventflow_postgres_data`, `eventflow_kafka_data`) were untouched.
- Kind cluster `eventflow` is left running for developer review.

## Known limitations

- Single control-plane Kind node, single-replica PostgreSQL, and single-node KRaft Kafka (`replication-factor=1`).
- Worker liveness probes verify process presence only (`/proc/1/cmdline`); deep lag/throughput metrics arrive in Phase 12.
- Plaintext internal Kafka, HTTP only, and `EMAIL_PROVIDER=console` for local development.
- No Helm, HPA, KEDA, Argo CD, Ingress controller, or AWS resources were introduced.

## Next task

Developer review of Phase 8. Do not begin Phase 9 (Helm and Autoscaling) without approval.
