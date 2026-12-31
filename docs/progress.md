# Development Progress

## Current position

- **Current phase:** Phase 15 — Load Testing and Performance Optimization (local Kind + Locust).
- **Last verified completed phases:** Phases 0–14 completed and committed (`da60e89`).
- **Phase 15 status:** Implemented and verified locally on `kind-eventflow` (committed in `2db11f2`). No AWS EKS/RDS/ElastiCache/MSK resources used (only the Terraform remote-state S3 bootstrap bucket exists in `ap-south-1`), no Karpenter installed, no new observability platforms added, no real emails sent, and zero persistent data deleted.

## Phase 15 implementation

- **Locust suite (`load-tests/`):**
  - `requirements.txt` (pinned `locust==2.48.0`, `requests==2.34.2`, `gevent==26.9.0`, `geventhttpclient==2.7.1`, isolated in gitignored `load-tests/.venv/`).
  - `locustfile.py` and `scenarios/{health_load,api_load,notification_load}.py`: health probes (`/api/health/`, optional `/healthz`), authenticated read API (`summary`, `list`, `status=delivered` filter, `detail`), synthetic notification creation (`@example.test`), status polling, controlled idempotency replay (`200`) and conflict (`409`), configurable `jwt`/`apikey` auth modes, and rate-limit (`429`) handling.
  - `scripts/{setup.sh,provision_test_data.py,run_load_test.sh,collect_metrics.sh,test_failure_recovery.sh}`: isolated synthetic tenant provisioning (`chmod 0600` in gitignored `load-tests/results/`), headless CSV/HTML execution (`smoke`, `moderate`, guarded `stress`), metrics snapshots, and non-destructive recovery testing.
  - `report-template.md` and `README.md` (concepts, commands, env vars, safety notes).
- **Git hygiene:** Updated `.gitignore` to ignore `load-tests/results/*` (keeping `.gitkeep`) and `load-tests/.venv/`.

## Phase 15 verification results (2026-12-28)

- **Environment:** `git` commit `da60e89` (live Kind still runs Argo CD-managed `f144c6346e50`), `12` CPU cores, `15Gi` RAM (`~4.6Gi` available baseline), `210G` free disk, `kind-eventflow` (`v1.37.0`), `EMAIL_PROVIDER=console`, `NOTIFICATION_RATE_LIMIT=60/60s` per tenant.
- **Locust benchmarks (`0.00%` unexpected errors across all runs):**
  - **Smoke (`10` users, `30s`, JWT, all scenarios):** `310` reqs, `10.40 RPS`, `0.00%` fail, avg `93ms`, p50 `29ms`, p95 `730ms`, p99 `1100ms` (`POST /api/auth/token/` setup avg `1090ms`, causing head-of-line blocking on `2` sync Gunicorn workers during ramp-up). All `23/23` created notifications delivered (`526 → 549`, `LAG=0`).
  - **API reads — JWT (`10` users, `30s`, `api` tag):** `371` reqs, `12.45 RPS`, `0.00%` fail, avg `45ms`, p50 `30ms`, p95 `71ms`, p99 `610ms` (`summary` p50 `28ms`/p95 `40ms`, `list` p50 `32ms`/p95 `66ms`).
  - **API reads — API key / PBKDF2 (`10` users, `30s`, `api` tag):** `124` reqs, `4.20 RPS`, `0.00%` fail, avg `1467ms`, p50 `1300ms`, p95 `3100ms`, p99 `3600ms` (**3.0× lower throughput, 43× higher median latency** vs JWT).
  - **Moderate (`30` users, `60s`, JWT, all scenarios, `4` tenants):** `1458` reqs, `24.38 RPS`, `0.00%` fail, avg `325ms`, p50 `180ms`, p95 `1100ms`, p99 `2200ms`. All `91/91` newly created notifications delivered (`549 → 640`, `LAG=0`).
- **Resource & cache snapshot after moderate load:** Node `1839m` (`15%` CPU), `5493Mi` (`35%` RAM); `backend` (`135m/122Mi`, `122m/122Mi`, `133m/123Mi`), `postgres-0` **`454m/48Mi`** (near `500m` limit!), `kafka-0` `450m/617Mi`, `notification-worker` `66m/74Mi`, `outbox-relay` `12m/63Mi`, `redis` `13m/9Mi`; Redis `keyspace_hits=714`, `keyspace_misses=112` (`~86.4%` hit ratio).
- **Autoscaling verification (zero conflicting controllers; no VPA CRD):**
  - **`backend` HPA (`1–3`, `70%` CPU, `scaleDown: 60s`):** scaled **`1 → 3`** (`cpu: 130%/70%`) under 30-user load, then returned **`3 → 2 → 1`** (`2%` CPU) cleanly within ~2 minutes after load ended.
  - **`notification-worker` KEDA (`1–3`, `lagThreshold: "10"`):** enqueued `180` synthetic console notifications (`scripts/test/generate-load.sh 180`). Lag spiked to `65` on `p0` (single-tenant key skew), KEDA metric hit **`30/10 (avg)`**, scaled **`1 → 3`** with 3 distinct consumers on `p0/p1/p2`, drained to `LAG=0` in `~18s` (`~10 msg/s`), **`820/820/820`** delivered with zero duplicates. Returned to `1` replica after cooldown/unpause.
- **Failure recovery (`./load-tests/scripts/test_failure_recovery.sh all`) — 4/4 PASS:**
  - `backend` pod restart: replaced & healthy in **`8s`**.
  - `notification-worker` restart: replaced & rejoined Kafka consumer group (`3` active consumers, `LAG=0`) in **`12s`**.
  - Temporary worker unavailability (KEDA paused at `0`, `15` queued console notifications): lag confirmed `15` (`no active members`), resumed KEDA, drained cleanly (`835` total / `835` distinct notifications / `835` distinct events).
  - Duplicate event replay (`bfb63109-f138-489a-a934-c413715ee7ad`): `NotificationDelivery` count remained **`1`**.
- **PostgreSQL query & index review (`EXPLAIN ANALYZE`):**
  - `outbox_pending_poll_idx` partial index actively used (`0.037 ms`).
  - `notifications_notification` list (`tenant_id + status + created_at DESC`): `Bitmap Index Scan` + filter + top-N sort (`0.156 ms` at 526 rows) — composite index is not yet needed locally, documented for large-tenant scale.
  - Summary query (`0.117 ms` on miss; Redis cached `30s`).
- **Identified real bottlenecks (documented, not speculatively changed):**
  1. `ApiKeyAuthentication` PBKDF2 `check_password()` on every `X-API-Key` request (measured: `43×` slower median than JWT).
  2. `DATABASE_CONN_MAX_AGE=0` default (`postgres-0` hit `454m/500m` CPU during 30-user load from per-request connection churn).
  3. `relay_outbox_batch` creates/closes a new `KafkaProducer` per batch and `publish_notification_event` calls `send().get()` + `flush()` per message with redundant serialize/deserialize.
  4. `Gunicorn --workers 2` sync workers cause head-of-line blocking during CPU-heavy login bursts (`POST /api/auth/token/` `1090ms`).
  5. `KafkaConsumer` `max_poll_records=10` with per-message synchronous `consumer.commit()`.
  6. Single-tenant `partition_key` skews burst load onto 1 of 3 partitions (expected for per-tenant ordering).
  7. `compose.yaml` has no container resource limits (unlike Helm values).
- **Existing tests & validations:**
  - Backend (ephemeral Postgres + Redis containers, mounted `backend/`): `Found 94 test(s)`, `Ran 91 tests in 3.606s`, `OK (skipped=3)` (Kafka integration tests skipped inside container; live Kafka verified on Kind).
  - Frontend: `npm test` (**12/12 passed**, `1.97s`), `npm run build` (**240ms**).
  - Helm lint (`values-local.yaml` + `gitops/environments/local/values.yaml`), Helm template, Kustomize (`base` + `monitoring`), `bash -n`, `shellcheck -e SC1091` → **PASS**.
  - Argo CD `eventflow`: **`Synced` + `Healthy`**.
- **Not executed / limitations:**
  - Stress test (`100` users) was implemented and documented behind `ALLOW_STRESS_TEST=true`, not run against the single-node cluster where 30 users already drove `postgres-0` to `454m/500m` CPU and `backend` to max `3` replicas.
  - EventFlow pods in Kind still run `f144c6346e50` (pre-Phase 12 `/metrics` endpoints), so Prometheus scrapes `kafka-exporter` and Kubernetes metrics; app-level `/metrics` await updating `gitops/environments/local/values.yaml` after pushing.
  - Retry behavior was verified via existing backend unit tests (no synthetic SES error injection run on the live cluster).

## Phase 14 implementation

- **AWS GitOps (`gitops/applications/aws/`, `gitops/environments/aws-dev/`):** Independent Argo CD Applications (`eventflow-aws-dev`, `external-secrets` `0.16.2`, `aws-load-balancer-controller` `1.12.0`), `aws-dev` values (`eventflow-values.yaml`, `monitoring-values.yaml`, `external-secrets.yaml` with `ClusterSecretStore` restricted to `eventflow` namespace and `REPLACE_WITH_*` placeholders — zero real account IDs, domains, cert ARNs, or secrets).
- **Dockerfiles & production settings:** Added non-root `HEALTHCHECK` instructions to `backend/Dockerfile` and `frontend/Dockerfile`; added `backend/config/settings/production.py` (`DEBUG=False`, strict `ALLOWED_HOSTS`, `DATABASE_SSLMODE=require`, TLS/HSTS/cookie/proxy hardening); added optional `KAFKA_SECURITY_PROTOCOL` / `KAFKA_SASL_MECHANISM` in `backend/messaging/kafka_client.py` (with explicit error guard for `OAUTHBEARER` requiring `aws-msk-iam-sasl-signer-python`).
- **Helm hardening (`infrastructure/helm/eventflow/`):** Added `postgres.enabled` / `redis.enabled` / `kafka.enabled` toggles (default `true` locally, `false` in `aws-dev`), `externalKafka.bootstrapServers`, `serviceaccounts.yaml` (IRSA annotations, `automountServiceAccountToken: false`), `pdb.yaml`, `networkpolicy.yaml` (`default-deny-ingress`), `seccompProfile: RuntimeDefault`, `readOnlyRootFilesystem` with `/tmp`/Nginx `emptyDir` mounts, and `startupProbe` on `backend`.
- **CI/CD & security scanning:** Extended `.github/workflows/ci.yml` with Trivy scans (`backend` image, `frontend` image, repo IaC/misconfig/secrets, rendered AWS Helm manifest; fails on fixable `HIGH,CRITICAL` using `.trivyignore`); added manual `workflow_dispatch` OIDC ECR publishing workflow `.github/workflows/aws-ecr-publish.yml` (zero static AWS keys).
- **Smoke test & docs:** Added `scripts/aws/smoke-test.sh` (mocks/skips real email sends), `docs/aws-deployment.md` (workflow, Route53/ACM, ESO wait behavior, dependency-ordered cleanup), `docs/aws-security.md` (IRSA matrix, hardening/exceptions, Trivy policy), and pre-deployment approval checklist in `docs/aws-cost-estimation.md`.

## Phase 14 verification results (2026-12-28)

- **Terraform (`v1.17.3`):** `./terraform/scripts/validate.sh` → **PASS** (`bootstrap` & `environments/dev` valid).
- **Shell & YAML:** `bash -n`, `shellcheck -e SC1091` (including `scripts/aws/smoke-test.sh` & `terraform/scripts/validate.sh`), all workflow & AWS GitOps YAML → **PASS**.
- **Helm & Kustomize:** `helm lint` + `helm template` for **both** local Kind (`StatefulSet`s present) and `aws-dev` (`StatefulSet`s omitted; `ServiceAccount`, `PodDisruptionBudget`, `NetworkPolicy`, `Ingress`, `readOnlyRootFilesystem: true` present); `kubectl kustomize` (`base` + `monitoring`) → **PASS**.
- **Docker images:** `eventflow-backend:phase14-local` (`user=eventflow`, Python `HEALTHCHECK`) and `eventflow-frontend:phase14-local` (`user=nginx`, `wget` `HEALTHCHECK`) → **PASS**.
- **Backend:** `manage.py check`, `makemigrations --check --dry-run`, **94/94 tests passed (`5.270s`)** with real Postgres/Redis/Kafka; `config.settings.production` `manage.py check --deploy` → **0 errors** (only intentional `security.W021`: `SECURE_HSTS_PRELOAD=False`).
- **Frontend:** `npm test` (**12/12 passed**) and `npm run build` (**285ms**); verified `api.js` embeds zero private credentials.
- **Local Kind unaffected:** Argo CD `eventflow` **`Synced` + `Healthy`**, `./scripts/ci/smoke-test.sh` → **PASS** (`ff7fb4af-00b9-405b-bdcc-9cb0cb053412` delivered).
- **Not executed locally (limitations):** `trivy`, `checkov`, and `tflint` are not installed locally (configured in GitHub Actions); live AWS/EKS/ALB/RDS/ElastiCache/MSK/SES/ECR integrations are unverified until explicitly approved.

## Phase 13 implementation

- **Terraform layout (`terraform/`, default region `ap-south-1`):**
  - `bootstrap/`: separate root module for versioned, encrypted, TLS-only, public-access-blocked S3 remote-state bucket (`prevent_destroy = true`, optional KMS, Terraform `>= 1.10` native lockfiles `use_lockfile = true` — no DynamoDB required).
  - `modules/`: 10 focused modules — `vpc` (public/private-app/isolated-DB subnets across 2 AZs, IGW, least-privilege SGs, optional `enable_nat_gateway = false`), `kms` (optional CMK with rotation), `s3` (hardened bucket with public block, encryption, versioning, TLS-only policy, lifecycle), `ecr` (private immutable `eventflow-backend`/`eventflow-frontend`, scan-on-push, lifecycle), `eks` (private cluster, OIDC/IRSA, CloudWatch logs, encrypted gp3 node group, IMDSv2 required, no SSH keys), `rds` (private PostgreSQL, encrypted, automated backups, `manage_master_user_password = true`), `elasticache` (private Redis-compatible, encryption in transit `required` + at rest), `msk` (optional, `enable_msk = false` default, private IAM TLS `9098`), `iam` (6 least-privilege IRSA roles; **only** `notification-worker` gets `ses:SendEmail`/`ses:SendRawEmail`; zero long-lived access keys), `secrets` (empty Secrets Manager containers only).
  - `environments/dev/`: `versions.tf`, `backend.tf.example` (`use_lockfile = true`), `variables.tf`, `main.tf`, `outputs.tf`, `terraform.tfvars.example`.
  - `scripts/validate.sh`: safe offline validation wrapper (`fmt -check -recursive`, `init -backend=false`, `validate`, optional `tflint`/`checkov`).
- **CI validation (`.github/workflows/ci.yml`):** Added `terraform-validation` job (`fmt -check`, `init -backend=false`, `validate` for both root modules, `TFLint`, and `Checkov` with `soft_fail: true`, zero AWS credentials, never runs `plan`/`apply` against AWS).
- **Documentation:** Created `terraform/README.md` and `docs/aws-cost-estimation.md` (no invented prices; references AWS Pricing Calculator); updated `docs/commands.md`, `docs/architecture.md`, `README.md`, and `AGENTS.md`.

## Phase 13 verification results (2026-12-28)

- **Terraform (`v1.17.3`):**
  - `terraform fmt -recursive terraform/` & `terraform fmt -check -recursive terraform/` → **PASS**.
  - `terraform -chdir=terraform/bootstrap init -backend=false` & `validate` → **`Success! The configuration is valid.`**
  - `terraform -chdir=terraform/environments/dev init -backend=false` & `validate` → **`Success! The configuration is valid.`**
- **Static & existing checks:**
  - `bash -n` & `shellcheck terraform/scripts/validate.sh` → **PASS**.
  - `.github/workflows/ci.yml` YAML syntax → **PASS**.
  - Secret/account-ID regex scan across `terraform/` source files → **clean** (zero hardcoded credentials, `aws_iam_access_key`s, passwords, or 12-digit account IDs).
  - `helm lint` (with `values-local.yaml` + `gitops/environments/local/values.yaml`) → **PASS** (`0` failed).
  - Frontend: `npm test` (**12/12 passed**) and `npm run build` (**196ms**) → **PASS**.
- **Not executed locally (limitations):**
  - `tflint` and `checkov` are not installed locally (configured in GitHub Actions `terraform-validation` job).
  - `terraform plan`/`apply` against AWS `environments/dev` intentionally **not run** during Phase 13 (remote-state S3 bootstrap bucket was provisioned separately afterwards; no EKS/RDS/ElastiCache/MSK workloads are active).
  - `kafka-python` needs `aws-msk-iam-sasl-signer-python` (or token provider) in Phase 14 before switching to MSK IAM auth.

## Phase 12 implementation

- **Application instrumentation (`backend/observability/`):**
  - `metrics.py`: Prometheus HTTP, active requests, DB query latency/count, notification create outcomes, outbox publish/recovery/backlog gauges, Kafka publish failures, worker processing count/latency/delivery/retries/invalid events. Strictly low-cardinality labels (zero `tenant_id`, `email`, `recipient`, `notification_id`, `event_id`, `api_key`). Gunicorn 2-worker multiprocess support (`PROMETHEUS_MULTIPROC_DIR` + `config/gunicorn.conf.py` `child_exit`). Internal `/metrics` rejects `X-Forwarded-For` without `METRICS_AUTH_TOKEN`, and Nginx returns `404` on `/metrics`. Dedicated internal servers on `outbox-relay:9101` and `notification-worker:9102`.
  - `context.py` + `logging.py`: structured single-line JSON logging (`LOG_FORMAT=json`) with `correlation_id`, `event_id`, `notification_id`, `trace_id`, `span_id`, and automatic secret/PII redaction (`ef_...`, `Bearer ...`, `password`, `token`, `api_key`, `recipient`, `email`, `subject`, `message`).
  - `tracing.py` + `notifications/migrations/0004_outboxevent_traceparent.py`: lightweight OpenTelemetry W3C `traceparent` propagation across HTTP → PostgreSQL `OutboxEvent.traceparent` → Kafka record headers → worker → email delivery (v1 Kafka JSON schema unchanged; delivery/offset semantics unchanged). Tempo architecture documented in `monitoring/README.md` (not deployed locally to keep RAM lean).
  - `middleware.py`: `X-Correlation-ID` propagation/sanitization, HTTP/DB metrics, OTel server spans, quiet `/api/health/` & `/metrics` access logging.
  - `POD_IP` Downward API added in `infrastructure/helm/eventflow/templates/backend.yaml` and `backend/config/settings/base.py` so Prometheus pod-IP scrapes pass `ALLOWED_HOSTS` without `*`.
- **Monitoring stack & GitOps:**
  - `gitops/applications/monitoring.yaml` (5 separate Argo CD `Application`s, no cascade finalizers).
  - `gitops/environments/local/{monitoring,loki,alloy,kafka-exporter}-values.yaml` (`ClusterIP` only, `local-null` Alertmanager receiver, Grafana admin secret from cluster-local `grafana-admin-credentials`, `2Gi` PVCs for Prometheus/Loki, `2d`/`24h` retention).
  - `monitoring/{kustomization.yaml,alerts/eventflow-alerts.yaml,servicemonitors/eventflow-servicemonitors.yaml,dashboards/*.json,README.md}` (5 dashboards, 9 alerts, 3 ServiceMonitors).
  - `scripts/monitoring/{install,status,port-forward,uninstall}.sh`.
  - Updated `.github/workflows/ci.yml` and `Jenkinsfile` (`compileall` includes `observability`, ShellCheck covers `scripts/monitoring/*.sh`, validates monitoring Kustomize/Argo CD/dashboard JSONs).

## Phase 12 verification results (2026-12-28)

- **Static validation:** `bash -n`, `shellcheck -e SC1091` across all scripts, `helm lint` (with `values-local.yaml` + `gitops/environments/local/values.yaml`), `kubectl kustomize monitoring`, YAML & JSON validation across 5 Argo CD monitoring apps and 5 dashboards → **PASS**.
- **Frontend:** `npm test` (**12/12 passed**) and `npm run build` (**452ms**) → **PASS**.
- **Backend:** `manage.py check`, `makemigrations --check --dry-run`, full test suite with real PostgreSQL + Redis + Kafka + 8 new observability tests (**94/94 passed in 6.345s**) → **PASS**.
- **Docker images built:** `eventflow-backend:phase12-local` (`user=eventflow`, `375.8MB`, rebuilt with `POD_IP`), `eventflow-frontend:phase12-local` (`user=nginx`, `74.1MB`).
- **Isolated live Phase 12 runtime check (Docker Compose network):** Gunicorn 2-worker `/metrics` aggregated all `6/6` `/api/health/` requests with zero high-cardinality labels; `/metrics` with `X-Forwarded-For` → **`403`**; Nginx `/metrics` → **`404`**; `outbox-relay:9101/metrics` → **`200`**; `notification-worker:9102/metrics` → **`200`**; single-line structured JSON logs verified.
- **Live Kind monitoring stack (`kind-eventflow / monitoring`):**
  - Releases deployed: `kps 96.11.1` (rev 2, Grafana `512Mi` limit + `/tmp/dashboards`), `loki 7.8.0`, `alloy 1.17.0`, `kafka-exporter 4.2.0`. **`9/9` Pods Running**, `0` restarts, `ClusterIP` only, `2Gi` PVCs bound for Prometheus and Loki.
  - **Grafana (`13.4.1`):** healthy, datasources `Prometheus`, `Loki`, `Alertmanager` provisioned, **5/5 EventFlow dashboards loaded** (`30` total with K8s built-ins).
  - **Prometheus:** `kafka-exporter` **`up=1`**, `kafka_consumergroup_lag{consumergroup="eventflow-notification-workers"}` = **`0`**, `kafka_topic_partitions{topic="notification.events"}` = **`3`**, `kube_horizontalpodautoscaler_status_current_replicas` reports both `backend=1` and `keda-hpa-notification-worker=1`; **9/9 EventFlow alert rules loaded** (`health=ok`, `state=inactive`).
  - **Alertmanager (`0.35.1`):** healthy with `local-null` receiver.
  - **Loki (`3.6.21`):** `/ready` `200`, actively ingesting logs from `backend`, `frontend`, `kafka`, `kafka-init`, `migrate`, `notification-worker`, `outbox-relay`, `postgres`, `redis`, `keda-*`.
  - **Resource usage:** Node `eventflow-control-plane` at `972m` CPU (`8%`), `5545Mi` RAM (`35%`); host retains `~5.7Gi` available RAM. Monitoring pods total `~1080Mi` RAM.
  - **Existing stack:** Argo CD `eventflow` remains **`Synced` + `Healthy`**, `./scripts/ci/smoke-test.sh` **PASS** (`ede94c7a-c347-457c-b06f-bd0d8a8e846c` delivered).
- **Pending post-push steps / known local limitations:**
  - `eventflow` in Kind still runs `f144c6346e50` (managed by Argo CD `selfHeal: true` from `origin/main`), so `ServiceMonitor/eventflow-backend` reports `400` and relay/worker ServiceMonitors await Phase 12 commit/push + `kind load` + updating `gitops/environments/local/values.yaml` + applying `gitops/applications/monitoring.yaml`.
  - Kind `local-path-provisioner` does not emit `kubelet_volume_stats_used_bytes` (works automatically on CSI/EBS in production).
  - Grafana Tempo is documented in `monitoring/README.md` but not deployed locally to stay within the host RAM budget.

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
