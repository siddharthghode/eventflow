# Development Progress

## Current position

- **Current phase:** Phase 9 — Helm chart and autoscaling (HPA + KEDA).
- **Last verified completed phases:** Phases 0–8 completed and committed (`91d5182` for Phase 8).
- **Phase 9 status:** Implemented and fully verified live on `kind-eventflow` (`kindest/node:v1.37.0`, `helm v4.3.0`, `metrics-server v0.9.2`, `kedacore/keda 2.21.2`). Chart updated on 2026-12-28 with `backend` HPA `1–3` + `behavior` stabilization windows, `notification-worker` KEDA `1–3` (matching 3 Kafka partitions), parameterized relay/worker commands, and live **both HPA and KEDA** scale-up verification. Ready for developer review.
- **Git:** Base Phase 9 commit `5d120ec` is on `origin/main`; chart polish, live HPA/KEDA re-verification, and `docs/helm-autoscaling.md` are uncommitted for developer review.

## Phase 9 implementation

- **Helm chart (`infrastructure/helm/eventflow/`):**
  - `Chart.yaml`, `values.yaml`, `values-local.yaml`.
  - Templates: `_helpers.tpl`, `namespace.yaml` (`namespace.create: false` default), `configmap.yaml` (sets `KAFKA_BOOTSTRAP_SERVERS` to FQDN `kafka.<ns>.svc.cluster.local:9092`), `postgres.yaml` (`StatefulSet` + `1Gi` PVC), `redis.yaml` (ephemeral `Deployment`), `kafka.yaml` (KRaft `StatefulSet` + `1Gi` PVC, advertises FQDN for cross-namespace KEDA access), `kafka-init-job.yaml` and `migration-job.yaml` (`post-install,post-upgrade` hooks with `before-hook-creation`), `backend.yaml` (omits static `replicas` when HPA is enabled; `checksum/config` annotation; `RollingUpdate` strategy), `outbox-relay.yaml`, `notification-worker.yaml` (omits static `replicas` when KEDA is enabled; Phase 6 `--mode all` covers due retries without a separate retry Deployment), `frontend.yaml` (K8s Nginx ConfigMap override), `ingress.yaml` (disabled by default), `hpa.yaml` (`autoscaling/v2`, `2–5` replicas at `70%` CPU), `keda-scaledobject.yaml` (`keda.sh/v1alpha1`, `1–5` replicas, `lagThreshold: "10"`), `NOTES.txt`.
  - No secrets stored in Helm values; references `secrets.existingSecret` (`eventflow-secrets`).
- **Permanent command reference:** Created `docs/commands.md` and added Rule 26 in `AGENTS.md` making it mandatory to maintain across every phase.
- **Reusable scripts (executable, `bash -n` and `shellcheck -e SC1091` clean):**
  - `scripts/lib/common.sh` (shared helpers, repo-root resolution, `confirm_destructive`).
  - `scripts/cluster/{create,start,stop,delete}.sh` (`start`/`stop` wrap Kind's Docker node containers; `delete` requires confirmation).
  - `scripts/docker/{build,load-images}.sh` (automatic `ctr --namespace=k8s.io images import --platform <arch>` fallback).
  - `scripts/kubernetes/{deploy,status,logs,port-forward}.sh`.
  - `scripts/helm/{install-keda,install,upgrade,uninstall}.sh` (`install-keda.sh` pins `2.21.2`; `uninstall.sh` requires confirmation and keeps PVCs).
  - `scripts/test/{smoke-test,generate-load}.sh` (console email provider only; no real emails).
  - Pinned `metrics-server` to `v0.9.2`, fixed the JSON patch syntax bug, and made patching idempotent in `scripts/k8s-metrics.sh`.

## Verification results

- `helm lint infrastructure/helm/eventflow -f infrastructure/helm/eventflow/values-local.yaml`: `1 chart(s) linted, 0 chart(s) failed`.
- `helm template`: rendered `1146` lines cleanly.
- `bash -n` and `shellcheck -e SC1091` across all scripts: passed with zero warnings/errors.
- Frontend tests (`cd frontend && npm test`): **12/12 passed**.
- Backend full test suite via Docker Compose (unit + real Postgres, Redis, and Kafka integration): **86/86 passed** (`5.618s`). `manage.py check` reported no issues and `manage.py makemigrations --check --dry-run` reported no pending migrations. Both `backend/.venv` and `backend/venv` were synced to `backend/requirements.txt`.
- Backend unit tests (`config.settings.testing` on host): **blocked by host Postgres permissions** (`permission denied to create database` when using the local host Postgres role).
- **Live Kind re-verification (2026-12-28):**
  - Recreated `kind-eventflow` (`kindest/node:v1.37.0`), loaded all 5 local images, installed `metrics-server v0.9.2` and `kedacore/keda 2.21.2`, deployed Helm release `eventflow` (`rev 1`).
  - **Pre-upgrade smoke test:** **PASS** (`2a9a65be-105b-433c-b566-f90b980f5c60` delivered).
  - **Backend CPU HPA live test (`1–3` replicas, target `70%`, `scaleUp: 0s`, `scaleDown: 60s`):** `1` (`1%`) → `2` (`139%`) → `3` (`378%` / `490%`, `3/3` Running) under temporary `hpa-load` pod (`12` concurrent threads hitting `/api/health/`). Postgres connections stayed low (`1 active`, `4 idle`, `5 system`). After deleting `hpa-load` (`2%`), scaled `3` → `2` → `1` cleanly.
  - **KEDA Kafka lag live test (`1–3` replicas, `lagThreshold: "10"`, 3 partitions):** Enqueued `400` simulated `console` notifications across 6 tenants. Lag hit **`30/10 (avg)`**, KEDA scaled `notification-worker` **`1 → 3`**, all 3 partitions drained to `LAG=0` with 3 distinct consumers (`p0: 157/157`, `p1: 220/220`, `p2: 144/144`), zero duplicates (`521` notifications, `521` delivered, `521` outbox published, `521` deliveries, `521` distinct notifications). Entered `ScaleDownStabilized` (`300s` default HPA window).
  - **Helm upgrade/rollback & persistence:** Upgraded to `rev 2` (`NOTIFICATION_SUMMARY_CACHE_TTL=45`, `521` rows intact), rolled back to `rev 1` (`rev 3`, `521` rows intact), post-rollback smoke test **PASS** (`51fcfb68-eb9f-4426-9252-6c7fa624f2e2` delivered).
  - **Node usage:** `1267m` CPU (`10%`), `2503Mi` RAM (`15%`).
  - See [helm-autoscaling.md](helm-autoscaling.md) for full concepts, timings, and troubleshooting.
- `metrics-server v0.9.2` verified: `kubectl top nodes` and `kubectl top pods -n eventflow` report real CPU/RAM metrics.
- `kedacore/keda 2.21.2` installed in `keda` namespace: all 3 KEDA pods `1/1 Running`, all 6 `keda.sh` CRDs registered.
- Clean Kustomize → Helm transition verified: PVCs (`postgres-data-postgres-0`, `kafka-data-kafka-0`) and `eventflow-secrets` preserved; `eventflow-migrate` (`Complete`) and `eventflow-kafka-init` (`Complete`) hooks finished cleanly without `--wait` deadlock.
- `./scripts/test/smoke-test.sh` against Helm stack: **PASS** (`180f8bd2-2e95-482e-adc9-e227e927d4bd` delivered, `summary={'total': 1, 'pending': 0, 'processing': 0, 'delivered': 1, 'failed': 0}`).
- `helm upgrade` (rev 2, `NOTIFICATION_SUMMARY_CACHE_TTL=45`) and `helm rollback eventflow 1` (rev 3): both passed cleanly.
- **Live KEDA Kafka lag autoscaling test:**
  - Enqueued 60 console notifications via `./scripts/test/generate-load.sh 60`.
  - `keda-hpa-notification-worker` scaled `notification-worker` from **`1` → `3` replicas** (`SuccessfulRescale: external metric s0-kafka-notification-events above target`), with 3 distinct consumers attached to partitions `0`, `1`, and `2`.
  - Deduplication verified: `notifications_total=62`, `notifications_delivered=62`, `outbox_published=62`, `deliveries_total=62`, `deliveries_distinct_notif=62` (**zero duplicates**), `LAG=0`.
  - HPA entered `ScaleDownStabilized` (default `300s` stabilization window when `minReplicaCount=1`).
- **`helm uninstall` + `helm install` persistence test:** PVCs (`162m` age) and all `62` DB rows + Kafka offsets (`partition 0: 1`, `partition 1: 61`, `LAG=0`) survived intact.
- **Observed resource usage (`kubectl top`):**
  - Node `eventflow-control-plane`: `874m` CPU (`7%`), `2540Mi` RAM (`16%`).
  - Pods: `backend` (`6m`/`119Mi`, `2m`/`119Mi`), `frontend` (`1m`/`9Mi`), `kafka-0` (`329m`/`616Mi`), `notification-worker` (`7m`/`73Mi`), `outbox-relay` (`4m`/`61Mi`), `postgres-0` (`13m`/`23Mi`), `redis` (`11m`/`8Mi`).

## Known limitations

- **KEDA `2.21.2` admission warning:** With `minReplicaCount: 1` (no `idleReplicaCount`), `pollingInterval` and `cooldownPeriod` only control status/event refresh; HPA's sync period and `behavior.scaleDown.stabilizationWindowSeconds` (default `300s`) govern scaling and scale-down delay.
- **Kafka partitions:** `notification.events` has `3` partitions, matching `autoscaling.notificationWorker.maxReplicas: 3`. Increasing `maxReplicas` beyond `3` requires increasing topic partitions first (which changes key hashing for future messages).
- **Host backend unit tests:** Blocked by local host Postgres role lacking `CREATEDB` permission (full 86/86 suite passes inside Docker Compose).
- **Single-node local setup:** Single control-plane Kind node, single-replica PostgreSQL, single-node KRaft Kafka (`replication-factor=1`), `EMAIL_PROVIDER=console`, no Ingress controller.
- No Argo CD, Jenkins, Terraform, or AWS resources introduced yet.

## Next task

Developer review of Phase 9. Do not begin Phase 10 (CI/CD) without approval.
