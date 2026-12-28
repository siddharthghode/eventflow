# Helm Packaging and Kubernetes Autoscaling Guide

This guide explains how EventFlow is packaged with **Helm** and scaled automatically on local **Kind** using **Metrics Server**, **Horizontal Pod Autoscaler (HPA)**, and **KEDA**. For day-to-day commands, see the single permanent command reference in [commands.md](commands.md).

## 1. What Helm is (and key terms)

**Helm** is the package manager for Kubernetes — similar to `pacman` on Arch Linux or `npm` for Node.js. Instead of editing and applying a dozen separate YAML files by hand, you package them together as a versioned **chart**.

- **Helm Chart ([infrastructure/helm/eventflow/](../infrastructure/helm/eventflow/)):** The complete package directory containing `Chart.yaml` (name, version, metadata), default configuration (`values.yaml`), environment overrides (`values-local.yaml`), and Kubernetes templates (`templates/`).
- **Template (`templates/*.yaml`):** Kubernetes manifests containing Go-template placeholders such as `{{ .Values.backend.image.tag }}` or `{{- if .Values.autoscaling.backend.enabled }}`.
- **Values (`values.yaml` / `values-local.yaml`):** Plain YAML key/value inputs injected into templates at render time.
  - `values.yaml` holds chart defaults.
  - `values-local.yaml` overrides only local Kind settings (for example, `EMAIL_PROVIDER=console` and `pullPolicy: IfNotPresent`).
  - Never put real passwords, API keys, or AWS credentials in values files — EventFlow references the pre-existing `eventflow-secrets` Secret.
- **Release:** A named installation of a chart inside a namespace (`eventflow` in namespace `eventflow`). Each install, upgrade, or rollback increments the release revision number.

### Chart layout

```text
infrastructure/helm/eventflow/
├── Chart.yaml
├── values.yaml
├── values-local.yaml
└── templates/
    ├── _helpers.tpl                 # Reusable label, image, and FQDN helpers
    ├── NOTES.txt                    # Post-install usage notes
    ├── namespace.yaml               # Optional namespace creation (disabled by default)
    ├── configmap.yaml               # Non-sensitive app settings (FQDN Kafka address)
    ├── postgres.yaml                # StatefulSet + 1Gi PVC + ClusterIP Service
    ├── redis.yaml                   # Ephemeral Deployment + ClusterIP Service
    ├── kafka.yaml                   # KRaft StatefulSet + 1Gi PVC + ClusterIP Service
    ├── kafka-init-job.yaml          # post-install/post-upgrade hook: topic setup
    ├── migration-job.yaml           # post-install/post-upgrade hook: Django migrations
    ├── backend.yaml                 # Stateless Deployment + ClusterIP Service
    ├── outbox-relay.yaml            # Stateless Deployment (no Service)
    ├── notification-worker.yaml     # Stateless Deployment (no Service)
    ├── frontend.yaml                # K8s Nginx ConfigMap + Deployment + ClusterIP Service
    ├── ingress.yaml                 # Optional Ingress (disabled locally)
    ├── hpa.yaml                     # autoscaling/v2 HPA for backend
    └── keda-scaledobject.yaml       # keda.sh/v1alpha1 ScaledObject for notification-worker
```

The original plain Kustomize manifests under [infrastructure/kubernetes/base/](../infrastructure/kubernetes/base/) remain intact for learning and fallback.

## 2. Helm lifecycle

- **Validate locally:** `helm lint` checks chart syntax and `helm template` prints rendered YAML without touching the cluster.
- **Install:** `./scripts/helm/install.sh` ensures `eventflow-secrets` exists, runs `helm lint`, executes `helm upgrade --install` **without** `--wait` (because `eventflow-migrate` and `eventflow-kafka-init` are `post-install` hooks while `backend`/`worker` initContainers wait for migrated tables and the Kafka topic), and then waits for workloads in dependency order via `kubectl rollout status`.
- **Upgrade:** `./scripts/helm/upgrade.sh` creates a new release revision. ConfigMap changes automatically trigger rolling restarts via the `checksum/config` pod template annotation.
- **Rollback:** `helm --kube-context kind-eventflow rollback eventflow <revision> -n eventflow` reverts to a previous release revision (creating a new revision number representing the reverted state).
- **Uninstall:** `./scripts/helm/uninstall.sh` removes the release's Deployments, Services, ConfigMaps, Jobs, HPA, and ScaledObject while **retaining** StatefulSet PVCs and `eventflow-secrets` so PostgreSQL and Kafka data survive.

## 3. Resource requests, limits, and local sizing

In Kubernetes:
- **Request** is the amount of CPU or memory guaranteed to a container when the scheduler chooses a node. If a node lacks enough unallocated requests, new Pods stay `Pending`.
- **Limit** is the ceiling a container cannot exceed. Exceeding a **CPU limit** throttles the container; exceeding a **memory limit** terminates it with `OOMKilled`.

EventFlow's configured resources in `values.yaml` (tuned for a single-node Kind cluster while leaving headroom for `kube-system`, `metrics-server`, and `keda`):

| Component | CPU request | CPU limit | Memory request | Memory limit | Notes |
|---|---:|---:|---:|---:|---|
| `backend` (Django/Gunicorn) | `100m` | `500m` | `256Mi` | `512Mi` | Matches suggested starting baseline |
| `frontend` (React/Nginx) | `25m` | `200m` | `32Mi` | `128Mi` | Measured local usage ~`1m` / `9Mi` |
| `outbox-relay` | `50m` | `300m` | `128Mi` | `256Mi` | Measured local usage ~`4m` / `61Mi` |
| `notification-worker` | `50m` | `300m` | `128Mi` | `256Mi` | Measured local usage ~`7m` / `73Mi` |
| `postgres` | `100m` | `500m` | `256Mi` | `512Mi` | Single-replica StatefulSet + `1Gi` PVC |
| `redis` | `50m` | `200m` | `64Mi` | `128Mi` | Ephemeral cache/rate-limit only |
| `kafka` | `250m` | `1000m` | `512Mi` | `1Gi` | Single-node KRaft broker + `1Gi` PVC |

> **Why `1000m` = 1 CPU core:** Kubernetes measures CPU in millicores (`m`). `100m` is 0.1 of a CPU core. All values are parameterized in `values.yaml` and should be revisited with real load-test metrics (Phase 15) before production sizing.

## 4. Metrics Server

**Metrics Server** collects live CPU and memory usage from each node's `kubelet` and exposes it through the Kubernetes `metrics.k8s.io` API. Both `kubectl top` and resource-based **HPA** depend on it.

- Installed separately into `kube-system` via `./scripts/k8s-metrics.sh install` (pinned to `v0.9.2`).
- **Kind TLS note:** Local Kind kubelets use self-signed certificates, so the script patches `--kubelet-insecure-tls` idempotently. **Security warning:** Never enable `--kubelet-insecure-tls` in production or cloud clusters (it disables kubelet TLS certificate verification and weakens man-in-the-middle protection).

## 5. Horizontal Pod Autoscaler (HPA) for Django

EventFlow defines an `autoscaling/v2` **HPA** ([hpa.yaml](../infrastructure/helm/eventflow/templates/hpa.yaml)) targeting `Deployment/backend`:

- `minReplicas: 1`, `maxReplicas: 3`
- Target CPU utilization: `70%` (relative to the container's `100m` CPU request)
- `behavior`:
  - `scaleUp.stabilizationWindowSeconds: 0` (up to `2` Pods per `30s`)
  - `scaleDown.stabilizationWindowSeconds: 60` (down to `1` Pod per `30s`)
- Static `spec.replicas` is **omitted** from `backend.yaml` whenever `autoscaling.backend.enabled` is `true`, so `helm upgrade` never fights HPA over replica count.

### HPA scaling formula

Kubernetes computes desired replicas using:

```text
desiredReplicas = ceil[ currentReplicas * ( currentMetricValue / desiredMetricValue ) ]
```

Example: if `1` `backend` Pod uses `160m` CPU against a `100m` request (`160%` utilization) and the target is `70%`:

```text
ceil[ 1 * (160 / 70) ] = ceil[ 2.29 ] = 3 replicas
```

`desiredReplicas` is clamped to `[minReplicas, maxReplicas]` (`[1, 3]`) and smoothed by `behavior.scaleDown.stabilizationWindowSeconds` so brief lulls do not cause thrashing.

### Why Django scales safely

- Django holds no in-process session state (JWT is stateless; refresh blacklist, users, tenants, API keys, and notifications live in PostgreSQL).
- Summary cache and rate-limit counters live in Redis, shared across all replicas.
- Tenant isolation (`X-Tenant-ID` membership check or API key lookup) runs identically on every replica.
- `DATABASE_CONN_MAX_AGE=0` avoids holding idle persistent connections open across short-lived replicas, and Gunicorn runs `2` workers per Pod (up to `3 * 2 = 6` API worker processes locally, well under PostgreSQL's default `max_connections=100`).

## 6. KEDA (Kubernetes Event-Driven Autoscaling)

**KEDA** is installed as its own pinned Helm release (`kedacore/keda 2.21.2`) in the `keda` namespace via `./scripts/helm/install-keda.sh`.

### Key KEDA components

- **KEDA Operator:** Watches `ScaledObject` resources, polls external event sources (such as Kafka), and automatically creates and manages an underlying Kubernetes `HorizontalPodAutoscaler` (`keda-hpa-notification-worker`).
- **KEDA Metrics Adapter:** Implements the Kubernetes External Metrics API (`external.metrics.k8s.io`) so the HPA can read metrics like Kafka consumer lag.
- **`ScaledObject`:** Custom Resource (`keda.sh/v1alpha1`) linking a target Deployment (`notification-worker`) to one or more triggers (`kafka`), thresholds, polling intervals, and min/max replica counts.
- **`TriggerAuthentication`:** Optional Custom Resource used to securely reference authentication credentials (Secrets, IAM/IRSA) for external event sources. EventFlow's local Kind Kafka broker uses plaintext internal traffic inside the cluster, so no `TriggerAuthentication` is required locally; production MSK/SASL clusters should configure one.

> **Important:** Do **not** create a separate manual HPA for `notification-worker` — KEDA creates and owns `keda-hpa-notification-worker`. Likewise, `notification-worker.yaml` omits `spec.replicas` when `autoscaling.notificationWorker.enabled` is `true`.

## 7. Kafka consumer lag and partition parallelism

**Consumer lag** is the difference between the latest offset written to a Kafka topic partition and the last offset committed by a consumer group (`log-end-offset - current-offset`). Rising lag means messages are arriving faster than workers are processing them.

EventFlow's `ScaledObject` ([keda-scaledobject.yaml](../infrastructure/helm/eventflow/templates/keda-scaledobject.yaml)) watches:
- Broker: `kafka.<namespace>.svc.cluster.local:9092` (Kafka advertises this FQDN so KEDA in the `keda` namespace can reach the broker in `eventflow`)
- Topic: `notification.events` (**3 partitions**)
- Consumer group: `eventflow-notification-workers`
- `lagThreshold: "10"` (roughly 1 worker per 10 lagging messages)
- `minReplicas: 1`, `maxReplicas: 3` (scale-to-zero disabled initially)
- `pollingInterval: 15`, `cooldownPeriod: 60`

> **KEDA 2.21.2 note:** When `minReplicaCount >= 1` (no `idleReplicaCount`), `pollingInterval` and `cooldownPeriod` only control status/event refresh; the Kubernetes HPA sync loop and default `scaleDown.stabilizationWindowSeconds` (`300s`) govern actual scaling and scale-down delay.

### Why partitions cap useful worker parallelism

Kafka assigns each partition to **at most one consumer** inside the same consumer group. Because `notification.events` has **3 partitions**:
- `1` worker consumes all 3 partitions.
- `2` workers split partitions (e.g., 2 + 1).
- `3` workers each own 1 partition (maximum parallelism).
- A **4th or 5th** worker in the same group would sit idle!

Increasing partition count later lets more workers consume in parallel, but it **changes key-to-partition hashing** for future messages (existing messages stay on their old partitions), which can temporarily break strict per-tenant ordering across the transition. Never alter persistent topic partitions without approval.

## 8. Retry processor and stateful services

### Retry processor scaling (Phase 6 review)

EventFlow's worker runs `manage.py run_notification_worker` in `--mode all`, which handles both Kafka consumption and due PostgreSQL retries inside the same process. Multiple replicas **are safe** because:
- Kafka consumer group offsets coordinate event delivery (with manual commits after durable PostgreSQL state updates).
- `NotificationDelivery` enforces unique `event_id` deduplication with `SELECT ... FOR UPDATE`.
- Due retry polling claims rows using `SELECT ... FOR UPDATE SKIP LOCKED` with `locked_at` stale-lock recovery.

If you ever split retries into a separate Deployment (`--mode retry`), do **not** scale it using Kafka consumer lag — retry backlogs live in PostgreSQL (`status='pending' AND next_retry_at <= now()`), not Kafka. Scale a dedicated retry processor based on PostgreSQL due-row count or keep it at `1` replica until measured demand justifies more.

### HPA vs. KEDA

| Feature | HPA (`backend`) | KEDA (`notification-worker`) |
|---|---|---|
| Best for | Synchronous HTTP/CPU workloads | Asynchronous queue / Kafka lag workloads |
| Metric source | Metrics Server (CPU / memory) | External event source (Kafka consumer lag) |
| Scale-to-zero | No (min `1`) | Supported (disabled here; min `1`) |
| Managed by | Native Kubernetes HPA controller | KEDA operator (creates its own HPA) |

### Why PostgreSQL, Redis, and Kafka are NOT autoscaled here

Stateful services hold durable data, replication quorums, and identity:
- Scaling **PostgreSQL** requires read replicas, primary election, and connection pooling — simply adding Pods would split data.
- Scaling **Kafka** requires broker IDs, replication factors, and partition rebalancing across disks.
- Local **Redis** is a single ephemeral cache/rate-limit instance; horizontal scaling requires Redis Cluster or Sentinel.

## 9. Live verification results (2026-12-28 on `kind-eventflow`)

- **Cluster & dependencies:** Kind `v1.37.0` (`eventflow-control-plane`, 12 CPUs / 15Gi host), `metrics-server v0.9.2`, `kedacore/keda 2.21.2` (3/3 KEDA pods Running, 6 CRDs registered), Helm chart `eventflow-0.1.0` (`appVersion: "0.9.0"`).
- **Smoke test (pre-upgrade & post-rollback):** **PASS** (API → Outbox → Kafka → Worker → `delivered`, console provider).
- **Backend CPU HPA (`1–3` replicas, target `70%`, `scaleUp` window `0s`, `scaleDown` window `60s`):**
  - Baseline: `1` replica (`cpu: 1%/70%`).
  - Temporary `hpa-load` pod hitting `http://backend:8000/api/health/` (12 concurrent threads):
    - `12:13:08`: `cpu: 139%/70%` → `SuccessfulRescale: New size: 2`.
    - `12:13:23`: `cpu: 378%/70%` → `SuccessfulRescale: New size: 3`.
    - `12:13:39`: `cpu: 490%/70%` (`3/3` Running), then load spread to `249%` → `181%`.
    - PostgreSQL connections during 3-replica peak: `1 active`, `4 idle`, `5 system` (well under default `max_connections=100`).
  - After deleting `hpa-load` (`cpu: 2%/70%`): scaled `3 → 2` (`12:16:00`, respecting `1 pod / 30s` `ScaleDownLimit`) and back to `1` (`12:17:16`).
- **Notification worker KEDA `ScaledObject` (`1–3` replicas, `lagThreshold: "10"`, 3 Kafka partitions):**
  - Enqueued `400` simulated `console` notifications across 6 tenants while `keda-hpa-notification-worker` stayed active.
  - `12:18:40`: `0/10 (avg)` → `1` replica.
  - `12:18:51`: **`30/10 (avg)`** → `SuccessfulRescale: New size: 3` (2 new Pods Running within 5s).
  - `12:19:01`: `0/10 (avg)` → `3/3` Running, all 3 partitions drained to `LAG=0` with 3 distinct consumers:
    - Partition `0`: `157/157` (`LAG=0`, `/10.244.0.27`)
    - Partition `1`: `220/220` (`LAG=0`, `/10.244.0.25`)
    - Partition `2`: `144/144` (`LAG=0`, `/10.244.0.26`)
  - Deduplication verified in PostgreSQL: `notifications_total=521`, `notifications_delivered=521`, `outbox_published=521`, `deliveries_total=521`, `deliveries_distinct_notif=521` (**zero duplicates**).
  - After draining, HPA entered `ScaleDownStabilized` (default `300s` stabilization window when `minReplicaCount=1`).
- **Helm upgrade & rollback persistence:**
  - `upgrade` to rev 2 (`config.NOTIFICATION_SUMMARY_CACHE_TTL=45`): all `521` rows intact.
  - `rollback` to rev 1 (rev 3): all `521` rows intact; post-rollback smoke test **PASS** (`51fcfb68-eb9f-4426-9252-6c7fa624f2e2` delivered).
- **Observed node usage after rollback:** `eventflow-control-plane` at `1267m` CPU (`10%`), `2503Mi` RAM (`15%`).

## 10. Troubleshooting autoscalers

```bash
# Inspect HPA status, metric values, and scaling events
kubectl --context kind-eventflow describe hpa backend -n eventflow

# Inspect KEDA ScaledObject and its generated HPA
kubectl --context kind-eventflow get scaledobject,hpa -n eventflow
kubectl --context kind-eventflow describe scaledobject notification-worker -n eventflow
kubectl --context kind-eventflow describe hpa keda-hpa-notification-worker -n eventflow

# Check KEDA operator logs (broker connectivity, trigger errors)
kubectl --context kind-eventflow logs -n keda deploy/keda-operator --tail=100

# Check Metrics Server logs if kubectl top or HPA shows <unknown>
kubectl --context kind-eventflow logs -n kube-system deploy/metrics-server --tail=50
```
