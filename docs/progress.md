# Development Progress

## Current position

- **Current phase:** Phase 11 — Argo CD and GitOps.
- **Last verified completed phases:** Phases 0–10 completed and committed (`a0d1f9f` for Phase 10 ShellCheck fix; GitHub Actions run `5224607...` **PASSED** in `1m4s`).
- **Phase 11 status:** Implemented and verified live on `kind-eventflow` (uncommitted for developer review). Argo CD `v3.6.7` (`argo/argo-cd 10.20.14`) installed in `argocd`, `eventflow` Application verified **`Synced` + `Healthy`**, self-healing (`30 → 99 → 30`), declarative reconciliation (`30 → 45 → 30`), PVC UIDs & `523` DB rows preserved, HPA/KEDA compatible, and post-sync smoke test **PASS**.

## Phase 11 implementation

- **Argo CD lifecycle scripts (`scripts/gitops/`):** `install-argocd.sh` (pinned chart `10.20.14`, `ClusterIP` only), `status-argocd.sh`, `port-forward-argocd.sh` (`https://127.0.0.1:8082`), `uninstall-argocd.sh` (`--cascade=orphan`, preserves EventFlow namespace/PVCs/data).
- **GitOps config (`gitops/`):** multi-source `gitops/applications/eventflow.yaml` (no cascade finalizer, `prune: true`, `selfHeal: true`), `gitops/environments/local/values.yaml` (explicit immutable SHA tag `f144c6346e50`, zero secrets), and `gitops/README.md`.
- **StatefulSet protection:** Added `argocd.argoproj.io/sync-options: Prune=false,Delete=false` to `StatefulSet/postgres` and `StatefulSet/kafka` only (Services remain normal).
- **Conflict avoidance (`Jenkinsfile`):** Replaced default direct deploy with `GitOps Handoff`; direct Helm deploy is gated behind break-glass `MANUAL_HELM_OVERRIDE` (default `false`) plus GitOps YAML/multi-values Helm validation.
- **GitHub Actions (`.github/workflows/ci.yml`):** Extended `infra-validation` to validate `scripts/gitops/*.sh`, Argo CD `Application` YAML, `gitops/environments/local/values.yaml` (rejecting `:latest`), multi-values `helm lint`/`helm template`, and StatefulSet `Prune=false,Delete=false` annotations. No cluster credentials exposed.

## Phase 11 verification results (2026-12-28)

- **Local validation:** `bash -n`, `shellcheck -e SC1091` across all scripts (including `scripts/gitops/*.sh`), YAML checks, `helm lint` + `helm template` with `-f values-local.yaml -f gitops/environments/local/values.yaml`, exact count `2` of `Prune=false,Delete=false` annotations (`postgres`, `kafka`) → **PASS**.
- **Argo CD installation:** `argo/argo-cd 10.20.14` (`v3.6.7`), `7/7` Pods `1/1 Running` (`0` restarts), `ClusterIP` only, `3` `argoproj.io` CRDs registered.
- **Live sync & health** (temporary verification Application targeting `origin/main` `a0d1f9f` with `f144c6346e50` Helm parameters, because Phase 11 is not yet pushed to GitHub): **`Synced` + `Healthy`** in `12s`; HPA (`cpu: 3%/70%`, `1–3`, `1`) and KEDA `ScaledObject` (`READY=True`, `0/10 avg`, `1–3`, `1`) unaffected.
- **Self-healing test:** Manual `kubectl patch` of `eventflow-config` `NOTIFICATION_SUMMARY_CACHE_TTL` `30 → 99` triggered `OutOfSync` and **automatically reverted to `30` (`Synced`) in ~3s**.
- **Reconciliation test:** Declarative parameter update `30 → 45` reconciled (`Synced`) in ~3s, then restored back to `30`.
- **Data & PVC preservation:** `kafka-data-kafka-0` (`8decfb91-...`) and `postgres-data-postgres-0` (`11e65288-...`) UIDs identical before and after sync; all `523` DB rows intact.
- **Smoke test (`./scripts/ci/smoke-test.sh`):** **PASS** (`f8c4894c-5fd6-4983-aab6-091658ddd28d` delivered).
- **Pending post-push step:** Once Phase 11 is committed and pushed to `origin/main`, apply `gitops/applications/eventflow.yaml` to switch the live Application to the multi-source `$values/gitops/environments/local/values.yaml` definition.

## Phase 10 implementation

- **GitHub Actions CI ([.github/workflows/ci.yml](../.github/workflows/ci.yml)):** `push`/`pull_request` on `main` + `workflow_dispatch`, least-privilege `permissions: contents: read`, zero secrets, 3 independent jobs (`backend-ci` on Python `3.12` with `postgres:16-alpine` & `redis:7-alpine` services, `frontend-ci` on Node `22`, `infra-validation` running `bash -n`, `shellcheck`, `docker compose config`, `helm lint`/`template` with SHA tags, `kubectl kustomize`, and local Docker builds without pushing).
- **Jenkins CD ([Jenkinsfile](../Jenkinsfile)):** 11 stages (`Checkout`, `Validate Configuration`, `Backend Checks and Tests`, `Frontend Tests and Build`, `Build Docker Images`, `Verify Docker Images`, `Helm Lint and Template Validation`, `Deployment Approval` with explicit `input` gate and no bypass flag, `Deploy to Kind`, `Kubernetes Rollout Checks`, `Smoke Tests`) plus `post` cleanup/reporting.
- **Isolated local Jenkins ([cicd/jenkins/](../cicd/jenkins/)):** `Dockerfile` (`jenkins/jenkins:lts-jdk17`, `kubectl v1.37.4`, `helm v4.3.0`, `kind v0.33.0`, `docker-ce-cli`, `shellcheck`, `python3`, preinstalled plugins), `plugins.txt`, and `compose.yaml` (`127.0.0.1:8081`, persistent `jenkins_home`, read-only kubeconfig mount, explicit Docker socket security warning).
- **Immutable image tagging & Helm stamp:** Uses 12-char Git SHA (`eventflow-backend:<sha>`, `eventflow-frontend:<sha>`). Added `config.EVENTFLOW_DEPLOYED_COMMIT` in `infrastructure/helm/eventflow/values.yaml` (default `"local"`) and `EVENTFLOW_KUBE_CONTEXT` override in `scripts/lib/common.sh`.
- **Reusable CI smoke test ([scripts/ci/smoke-test.sh](../scripts/ci/smoke-test.sh)):** Checks Helm status, `EVENTFLOW_DEPLOYED_COMMIT`, workload/Job readiness, and runs `scripts/test/smoke-test.sh`.
- **Documentation:** Created [cicd.md](cicd.md) and updated [commands.md](commands.md), [architecture.md](architecture.md), [README.md](../README.md), and [AGENTS.md](../AGENTS.md).

## Phase 10 verification results (2026-12-28)

- **YAML syntax:** `.github/workflows/ci.yml`, `cicd/jenkins/compose.yaml`, `infrastructure/helm/eventflow/values.yaml` → **OK**.
- **Jenkins Compose validation:** `docker compose -f cicd/jenkins/compose.yaml config --quiet` → **OK**.
- **Pinned tool URLs in `cicd/jenkins/Dockerfile`:** `kubectl v1.37.4`, `helm v4.3.0`, `kind v0.33.0` → all returned HTTP `206`.
- **Shell checks:** `bash -n` and `shellcheck -e SC1091,SC2034` across all scripts (including `scripts/ci/smoke-test.sh`) → **OK**.
- **Immutable SHA build, verify, load, Helm upgrade, & CI smoke test on `kind-eventflow`:**
  - Built `eventflow-backend:f144c6346e50` (`user=eventflow`, `369MB`) and `eventflow-frontend:f144c6346e50` (`user=nginx`, `74MB`).
  - `helm lint` + `helm template` with SHA overrides: **PASS**.
  - Loaded both images into `kind-eventflow` and upgraded release `eventflow` to **revision 4**.
  - Verified live Deployment images all match `f144c6346e50` and `configmap/eventflow-config` reports `EVENTFLOW_DEPLOYED_COMMIT=f144c6346e50`.
  - `./scripts/ci/smoke-test.sh`: **PASS** (`7216fbd3-9c03-42d1-8b70-734fc7155614` delivered).
- **GitHub Actions CI run `52243694835` (`78ff2ab`):** `backend-ci` **PASSED** (`40s`), `frontend-ci` **PASSED** (`11s`), `infra-validation` failed on `shellcheck -e SC1091` reporting 5 `SC2034` warnings in sourced library `scripts/lib/common.sh`. Fixed by scoping `# shellcheck disable=SC2034` to `scripts/lib/common.sh` (keeping `SC2034` active on all other scripts); push pending developer approval to re-run CI.
- **Not executed yet (requires manual run):** Live Jenkins controller UI build/approval gate (requires building/starting `cicd/jenkins/compose.yaml`).
- **Known limitations:** No Trivy/Checkov/SonarQube scans yet, no Ruff/ESLint configured in app lockfiles, Docker socket mount in local Jenkins is root-equivalent (local dev only), and Helm rollback does not revert database migrations.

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

Developer review of Phase 11 (commit/push to `origin/main`, then apply `gitops/applications/eventflow.yaml`). Do not begin Phase 12 (Observability) without approval.
