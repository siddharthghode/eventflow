# EventFlow Command Reference

Single permanent command reference for EventFlow. Update this file during and after every phase. All commands assume you are in the repository root unless noted otherwise.

> **Arch Linux note:** Install packages with `pacman` (never `apt`). Use `./scripts/...` wrappers where available; the underlying commands are listed alongside them.

---

## 1. Environment and prerequisite checks

Verify required local tools and daemon access:

```bash
# Check installed versions / availability
python3 --version
node --version && npm --version
docker --version && docker compose version
kind --version
kubectl version --client
helm version
command -v shellcheck || echo "shellcheck not installed (optional)"

# Verify Docker daemon is reachable
docker info >/dev/null && echo "Docker OK"

# Check host CPU and RAM before sizing Kind workloads
nproc && free -h
```

Install missing CLI tools on Arch Linux (run manually — scripts never install system packages):

```bash
sudo pacman -S helm shellcheck
```

---

## 2. Git commands

```bash
# Check working tree status and recent history
git status
git log -n 10 --oneline

# Review uncommitted changes
git diff
git diff --stat

# Stage and commit (only when explicitly requested / approved)
git add <files>
git commit -m "feat: <summary>"
```

---

## 3. Backend setup and development

```bash
# Set up virtual environment and install pinned dependencies
cd backend
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env

# Generate a local Django secret key
.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(64))'

# Run system checks, apply migrations, and start dev server (http://127.0.0.1:8000)
.venv/bin/python manage.py check
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver

# Transactional outbox relay and inspection
.venv/bin/python manage.py relay_outbox
.venv/bin/python manage.py relay_outbox --once
.venv/bin/python manage.py manage_outbox --status pending
.venv/bin/python manage.py manage_outbox --status failed
.venv/bin/python manage.py manage_outbox --retry-failed --limit 20

# Notification worker (default --mode all runs both Kafka consumer and due retries)
.venv/bin/python manage.py run_notification_worker
.venv/bin/python manage.py run_notification_worker --mode consume
.venv/bin/python manage.py run_notification_worker --mode retry --once
```

---

## 4. Frontend setup and development

```bash
cd frontend
npm install
cp .env.example .env   # optional; defaults proxy to http://127.0.0.1:8000
npm run dev            # http://127.0.0.1:5173
npm run build          # production bundle in frontend/dist/
npm test               # Vitest unit tests
```

---

## 5. PostgreSQL commands

```bash
# Local Arch Linux service (when not using Docker/Kind)
sudo systemctl start postgresql
sudo -iu postgres psql -d eventflow

# Inside Kubernetes (interactive psql shell)
kubectl --context kind-eventflow exec -it -n eventflow statefulset/postgres -- \
  psql -U eventflow -d eventflow

# Quick notification/outbox/delivery counts in Kubernetes
kubectl --context kind-eventflow exec -n eventflow statefulset/postgres -- \
  psql -U eventflow -d eventflow -c \
  "SELECT 'notifications', count(*) FROM notifications_notification
   UNION ALL SELECT 'outbox_published', count(*) FROM notifications_outboxevent WHERE status='published'
   UNION ALL SELECT 'deliveries_delivered', count(*) FROM notifications_notificationdelivery WHERE status='delivered';"
```

---

## 6. Redis commands

```bash
# Local Arch Linux Valkey / Redis
valkey-cli ping 2>/dev/null || redis-cli ping   # Expected: PONG

# Inside Kubernetes
kubectl --context kind-eventflow exec -n eventflow deploy/redis -- redis-cli ping
```

---

## 7. Kafka commands

```bash
# Standalone Phase 4 local KRaft broker (Docker, published on 127.0.0.1:9092)
./scripts/kafka-local.sh start
./scripts/kafka-local.sh status
./scripts/kafka-local.sh stop

# Describe notification.events topic inside Kubernetes
kubectl --context kind-eventflow exec -n eventflow statefulset/kafka -- \
  /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka.eventflow.svc.cluster.local:9092 \
  --describe --topic notification.events

# Inspect consumer group offsets and lag inside Kubernetes
kubectl --context kind-eventflow exec -n eventflow statefulset/kafka -- \
  /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka.eventflow.svc.cluster.local:9092 \
  --describe --group eventflow-notification-workers
```

---

## 8. Docker and Docker Compose

```bash
# Build local application images (used by both Compose and Kind)
./scripts/docker/build.sh
# Equivalent:
docker build -t eventflow-backend:local backend
docker build -t eventflow-frontend:local frontend

# Load local images into Kind (automatic ctr fallback for multi-arch base images)
./scripts/docker/load-images.sh
./scripts/docker/load-images.sh --force   # reload even if already present

# Docker Compose full local stack (http://127.0.0.1:8080, API docs :8000/api/docs/)
cp .env.compose.example .env              # optional; customize secrets
docker compose config
docker compose build
docker compose up -d
docker compose ps
docker compose logs -f backend outbox-relay notification-worker
docker compose down                       # keeps postgres_data and kafka_data volumes
```

> **Warning:** `docker compose down -v` **permanently deletes** `postgres_data` and `kafka_data`.

---

## 9. Kubernetes and Kind

### Cluster lifecycle scripts

Kind has no native `kind start` or `kind stop` command. `start.sh` and `stop.sh` safely start/stop Kind's underlying Docker node containers while preserving PVCs and cluster state.

```bash
./scripts/cluster/create.sh    # Create Kind cluster from infrastructure/kubernetes/kind-config.yaml
./scripts/cluster/start.sh     # Resume stopped Kind node container(s) and wait for Ready
./scripts/cluster/stop.sh      # Stop Kind node container(s) (keeps PVCs and state)
./scripts/cluster/delete.sh    # Delete Kind cluster (prompts for confirmation!)
```

### Kustomize deployment (Phase 8 — kept until Helm is fully validated)

```bash
./scripts/kubernetes/deploy.sh              # Ensure secret, apply Kustomize base, wait until ready
kubectl kustomize infrastructure/kubernetes/base   # Render without applying
kubectl --context kind-eventflow apply -k infrastructure/kubernetes/base
```

### All-in-one Phase 8 helper

```bash
./scripts/k8s-local.sh start [--build]
./scripts/k8s-local.sh status
./scripts/k8s-local.sh port-forward [port]
./scripts/k8s-local.sh stop
./scripts/k8s-local.sh delete               # Deletes cluster & PVCs
```

### Inspection and port forwarding

```bash
./scripts/kubernetes/status.sh                  # Nodes, pods, services, PVCs, Jobs, HPA, KEDA, Kafka lag, top
./scripts/kubernetes/port-forward.sh            # http://127.0.0.1:8080 -> svc/frontend:8080
./scripts/kubernetes/port-forward.sh backend    # http://127.0.0.1:8000 -> svc/backend:8000

kubectl --context kind-eventflow get nodes -o wide
kubectl --context kind-eventflow get pods,services,pvc,jobs -n eventflow
```

---

## 10. Helm commands

Recommended deployment method once `helm` is installed and validated. Chart lives at `infrastructure/helm/eventflow/`.

```bash
# Lint and render templates locally (no cluster changes)
helm lint infrastructure/helm/eventflow -f infrastructure/helm/eventflow/values-local.yaml
helm template eventflow infrastructure/helm/eventflow \
  --namespace eventflow \
  -f infrastructure/helm/eventflow/values-local.yaml

# Install or upgrade via scripts (ensures Secret exists; avoids --wait deadlock on post-install hooks)
./scripts/helm/install.sh
./scripts/helm/upgrade.sh
./scripts/helm/upgrade.sh --set backend.image.tag=local

# Equivalent raw Helm install/upgrade
helm --kube-context kind-eventflow upgrade --install eventflow infrastructure/helm/eventflow \
  --namespace eventflow --create-namespace \
  -f infrastructure/helm/eventflow/values-local.yaml

# Inspect releases and history
helm --kube-context kind-eventflow list -n eventflow
helm --kube-context kind-eventflow status eventflow -n eventflow
helm --kube-context kind-eventflow history eventflow -n eventflow

# Rollback to a previous revision
helm --kube-context kind-eventflow rollback eventflow <revision> -n eventflow

# Uninstall (prompts for confirmation; StatefulSet PVCs are RETAINED)
./scripts/helm/uninstall.sh
helm --kube-context kind-eventflow uninstall eventflow -n eventflow
```

> **Note:** Never pass `--wait` on the very first `helm install` because `eventflow-migrate` and `eventflow-kafka-init` are `post-install` hooks, while `backend`/`outbox-relay`/`notification-worker` initContainers wait for those migrated tables and Kafka topic. Use `./scripts/helm/install.sh`, which runs `helm upgrade --install` and then waits via `kubectl rollout status`.

---

## 11. Autoscaling commands (metrics-server, HPA, KEDA)

### Metrics Server (CPU/RAM metrics for `kubectl top` and HPA)

Pinned default version: `v0.9.2` (Kind requires `--kubelet-insecure-tls`; **do not** use that flag in production).

```bash
./scripts/k8s-metrics.sh install    # Install pinned metrics-server in kube-system & print snapshot
./scripts/k8s-metrics.sh status     # One-shot CPU/RAM snapshot
./scripts/k8s-metrics.sh live       # Watch eventflow pods every 2s (Ctrl-C to exit)
./scripts/k8s-metrics.sh nodes      # Watch node usage every 2s
./scripts/k8s-metrics.sh all        # Watch all namespaces every 2s
```

### KEDA (Kafka lag-based scaling for `notification-worker`)

Cluster-level dependency installed into the `keda` namespace (pinned chart version `2.21.2` by default; override with `KEDA_CHART_VERSION`).

```bash
./scripts/helm/install-keda.sh

# Check KEDA operator, metrics adapter, CRDs, and ScaledObjects
kubectl --context kind-eventflow get pods -n keda
kubectl --context kind-eventflow get crd | grep keda.sh
kubectl --context kind-eventflow get scaledobjects -n eventflow
kubectl --context kind-eventflow describe scaledobject notification-worker -n eventflow
```

> **KEDA 2.21.2 note:** With `minReplicaCount: 1` (no `idleReplicaCount`), `pollingInterval` and `cooldownPeriod` control status/event refresh only; Kubernetes HPA's sync loop and `behavior.scaleDown.stabilizationWindowSeconds` (default `300s`) govern scaling and scale-down delay. Also note that `notification.events` has `3` partitions by default, so worker replicas above `3` sit idle unless partitions are increased.

### HPA (`backend` CPU autoscaling)

```bash
kubectl --context kind-eventflow get hpa -n eventflow
kubectl --context kind-eventflow describe hpa backend -n eventflow
kubectl --context kind-eventflow get deploy backend notification-worker -n eventflow -w
```

### Controlled load test (console email provider — no real emails sent)

```bash
# Enqueue 40 notifications + outbox events into PostgreSQL (bypasses 60/min HTTP rate limit)
./scripts/test/generate-load.sh 40

# Watch Kafka consumer group lag and scaling reactions
kubectl --context kind-eventflow exec -n eventflow statefulset/kafka -- \
  /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka.eventflow.svc.cluster.local:9092 \
  --describe --group eventflow-notification-workers
kubectl --context kind-eventflow get hpa,scaledobjects,pods -n eventflow -w
```

---

## 12. Application testing

```bash
# Backend unit tests (from backend/, requires local Postgres role with CREATEDB)
cd backend
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test

# Full backend test suite via Docker Compose (unit + real Postgres, Redis, Kafka integration)
# Requires Compose postgres, redis, and kafka services running (`docker compose up -d postgres redis kafka`).
docker compose run --rm --no-deps \
  -v "$(pwd)/backend:/app:ro" \
  -e DJANGO_SETTINGS_MODULE=config.settings.testing \
  -e EVENTFLOW_REDIS_INTEGRATION=1 \
  -e EVENTFLOW_KAFKA_INTEGRATION=1 \
  -e REDIS_URL=redis://redis:6379/15 \
  -e KAFKA_BOOTSTRAP_SERVERS=kafka:9092 \
  backend python manage.py test

# Frontend unit tests and production build (from frontend/)
cd frontend
npm test
npm run build

# Shell script syntax checks (and ShellCheck if installed)
bash -n scripts/*.sh scripts/lib/*.sh scripts/cluster/*.sh scripts/docker/*.sh \
  scripts/kubernetes/*.sh scripts/helm/*.sh scripts/test/*.sh
shellcheck scripts/*.sh scripts/lib/*.sh scripts/cluster/*.sh scripts/docker/*.sh \
  scripts/kubernetes/*.sh scripts/helm/*.sh scripts/test/*.sh

# Live Kubernetes end-to-end smoke test (API -> Outbox -> Kafka -> Worker -> Delivered)
./scripts/test/smoke-test.sh
```

---

## 13. Logs and troubleshooting

```bash
# Stream logs for any EventFlow component
./scripts/kubernetes/logs.sh backend 100
./scripts/kubernetes/logs.sh outbox-relay 100
./scripts/kubernetes/logs.sh notification-worker 100
./scripts/kubernetes/logs.sh frontend 50
./scripts/kubernetes/logs.sh postgres 50
./scripts/kubernetes/logs.sh kafka 50
./scripts/kubernetes/logs.sh migrate 100
./scripts/kubernetes/logs.sh kafka-init 100

# Inspect failing Pods and cluster events
kubectl --context kind-eventflow describe pod -n eventflow <pod-name>
kubectl --context kind-eventflow get events -n eventflow --sort-by=.lastTimestamp

# Resource consumption
kubectl --context kind-eventflow top nodes
kubectl --context kind-eventflow top pods -n eventflow
```

---

## 14. Cleanup and reset commands

> **Warning:** Every command below that deletes PVCs, volumes, or the Kind cluster **permanently destroys local data**.

```bash
# Stop Kind without losing data (recommended daily stop)
./scripts/cluster/stop.sh

# Uninstall Helm release (retains PVCs and eventflow-secrets)
./scripts/helm/uninstall.sh

# Uninstall KEDA from the cluster
helm --kube-context kind-eventflow uninstall keda -n keda

# Delete the Kind cluster and ALL PVCs (prompts for confirmation)
./scripts/cluster/delete.sh

# Reset Docker Compose data completely (unrelated to Kind)
docker compose down -v
```

---

## 15. CI/CD commands (Phase 10 — GitHub Actions and Jenkins)

See [cicd.md](cicd.md) for pipeline explanations, plugin list, security notes, and troubleshooting.

```bash
# Build & verify immutable commit-SHA images locally
IMAGE_TAG="$(git rev-parse --short=12 HEAD)"
EVENTFLOW_BACKEND_IMAGE="eventflow-backend:${IMAGE_TAG}" \
EVENTFLOW_FRONTEND_IMAGE="eventflow-frontend:${IMAGE_TAG}" \
  ./scripts/docker/build.sh

# Validate Helm templates with immutable SHA tag overrides
helm lint infrastructure/helm/eventflow -f infrastructure/helm/eventflow/values-local.yaml
helm template eventflow infrastructure/helm/eventflow \
  --namespace eventflow \
  -f infrastructure/helm/eventflow/values-local.yaml \
  --set backend.image.tag="${IMAGE_TAG}" \
  --set outboxRelay.image.tag="${IMAGE_TAG}" \
  --set notificationWorker.image.tag="${IMAGE_TAG}" \
  --set frontend.image.tag="${IMAGE_TAG}" \
  --set-string config.EVENTFLOW_DEPLOYED_COMMIT="${IMAGE_TAG}" >/dev/null

# Load immutable images into Kind and upgrade via Helm
EVENTFLOW_BACKEND_IMAGE="eventflow-backend:${IMAGE_TAG}" \
EVENTFLOW_FRONTEND_IMAGE="eventflow-frontend:${IMAGE_TAG}" \
  ./scripts/docker/load-images.sh
helm --kube-context kind-eventflow upgrade --install eventflow infrastructure/helm/eventflow \
  --namespace eventflow --create-namespace \
  -f infrastructure/helm/eventflow/values-local.yaml \
  --set backend.image.tag="${IMAGE_TAG}" \
  --set outboxRelay.image.tag="${IMAGE_TAG}" \
  --set notificationWorker.image.tag="${IMAGE_TAG}" \
  --set frontend.image.tag="${IMAGE_TAG}" \
  --set-string config.EVENTFLOW_DEPLOYED_COMMIT="${IMAGE_TAG}"

# Run CI/CD readiness + end-to-end smoke test
./scripts/ci/smoke-test.sh

# Inspect currently deployed commit stamp and rollback history
kubectl --context kind-eventflow -n eventflow get configmap eventflow-config \
  -o jsonpath='{.data.EVENTFLOW_DEPLOYED_COMMIT}{"\n"}'
helm --kube-context kind-eventflow history eventflow -n eventflow

# Roll back application/image tags (does NOT undo DB migrations)
helm --kube-context kind-eventflow rollback eventflow <revision> -n eventflow

# Start isolated local Jenkins controller (http://127.0.0.1:8081)
export DOCKER_GID="$(stat -c '%g' /var/run/docker.sock)"
docker compose -f cicd/jenkins/compose.yaml config --quiet
docker compose -f cicd/jenkins/compose.yaml build
docker compose -f cicd/jenkins/compose.yaml up -d
docker exec eventflow-jenkins cat /var/jenkins_home/secrets/initialAdminPassword
```

---

## 16. GitOps commands (Phase 11 — Argo CD)

See [gitops/README.md](../gitops/README.md) for CI vs. CD vs. GitOps, managed resources, safe pruning, image update workflow, and troubleshooting.

```bash
# Install Argo CD (pinned chart 10.20.14 / v3.6.7, ClusterIP only)
./scripts/gitops/install-argocd.sh

# Check Argo CD pods, CRDs, and EventFlow sync/health
./scripts/gitops/status-argocd.sh

# Forward Argo CD UI locally over HTTPS (never exposed publicly)
./scripts/gitops/port-forward-argocd.sh   # https://127.0.0.1:8082

# Retrieve initial admin password locally
kubectl --context kind-eventflow -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d; echo

# Apply the GitOps Application (after pushing gitops/ to origin/main)
kubectl --context kind-eventflow apply -f gitops/applications/eventflow.yaml

# Trigger/verify self-healing on a non-destructive ConfigMap field
kubectl --context kind-eventflow -n eventflow patch cm eventflow-config \
  --type merge -p '{"data":{"NOTIFICATION_SUMMARY_CACHE_TTL":"99"}}'
./scripts/gitops/status-argocd.sh

# Uninstall Argo CD safely (keeps EventFlow namespace, PVCs, PostgreSQL, Kafka)
./scripts/gitops/uninstall-argocd.sh
```

---

## 17. Observability commands (Phase 12 — Prometheus, Grafana, Loki, Alloy, Alertmanager)

See [monitoring/README.md](../monitoring/README.md) for concepts, PromQL/LogQL queries, alert thresholds, resource budgets, and Grafana Tempo tracing architecture.

```bash
# Install or upgrade the lightweight monitoring stack in namespace "monitoring"
./scripts/monitoring/install.sh

# Check pods, services, PVCs, ServiceMonitors, PrometheusRules, dashboards, and resource usage
./scripts/monitoring/status.sh

# Forward monitoring UIs locally (ClusterIP only — never exposed publicly)
./scripts/monitoring/port-forward.sh grafana        # http://127.0.0.1:3000
./scripts/monitoring/port-forward.sh prometheus     # http://127.0.0.1:9090
./scripts/monitoring/port-forward.sh alertmanager   # http://127.0.0.1:9093
./scripts/monitoring/port-forward.sh loki           # http://127.0.0.1:3100

# Retrieve the locally generated Grafana admin password
kubectl --context kind-eventflow -n monitoring get secret grafana-admin-credentials \
  -o jsonpath='{.data.admin-password}' | base64 -d; echo

# Validate monitoring Kustomize manifests & Argo CD Applications locally
kubectl kustomize monitoring >/dev/null

# Activate monitoring via Argo CD (after pushing Phase 12 to origin/main)
kubectl --context kind-eventflow apply -f gitops/applications/monitoring.yaml

# Uninstall monitoring safely (retains PVCs and leaves EventFlow untouched)
./scripts/monitoring/uninstall.sh
```

---

## 18. Terraform commands (Phase 13 — offline validation only)

See [terraform/README.md](../terraform/README.md) for concepts, traffic flows, NAT trade-offs, and bootstrap workflow, and [docs/aws-cost-estimation.md](aws-cost-estimation.md) for cost categories.

> **Important:** Phase 13 is **configuration and offline validation only**. Do **not** run `terraform apply` or `terraform destroy` without explicit approval and a cost review.

```bash
# Check Terraform version
terraform version

# Format check across all Terraform files
terraform fmt -recursive -check terraform/

# Initialize (no remote backend, no AWS credentials) and validate each root module
terraform -chdir=terraform/bootstrap init -backend=false
terraform -chdir=terraform/bootstrap validate

terraform -chdir=terraform/environments/dev init -backend=false
terraform -chdir=terraform/environments/dev validate

# Run bundled offline validation script (also runs tflint/checkov when installed)
./terraform/scripts/validate.sh
```

---

## 19. AWS deployment & security commands (Phase 14 — offline validation only)

See [docs/aws-deployment.md](aws-deployment.md), [docs/aws-security.md](aws-security.md), and [docs/aws-cost-estimation.md](aws-cost-estimation.md).

> **Important:** Do **not** run `terraform apply`, push to ECR, or deploy AWS resources without explicit approval and cost review.

```bash
# Render & lint Helm chart using AWS EKS dev values (disables bundled Postgres/Redis/Kafka)
helm lint infrastructure/helm/eventflow -f gitops/environments/aws-dev/eventflow-values.yaml
helm template eventflow infrastructure/helm/eventflow \
  --namespace eventflow \
  -f gitops/environments/aws-dev/eventflow-values.yaml >/dev/null

# Optional local Trivy scan (when trivy is installed)
trivy fs --scanners vuln,misconfig,secret --severity HIGH,CRITICAL --ignore-unfixed .

# Run Django production deployment security checks locally (no real AWS connection)
DJANGO_SETTINGS_MODULE=config.settings.production \
DJANGO_SECRET_KEY=replace-with-local-check-key \
DJANGO_ALLOWED_HOSTS=api.example.test \
REDIS_URL=rediss://redis.example.test:6379/0 \
DATABASE_HOST=db.example.test \
DATABASE_PASSWORD=replace-with-local-check-password \
  backend/.venv/bin/python backend/manage.py check --deploy

# Production readiness smoke test (safe default: mocks/skips real email sends)
./scripts/aws/smoke-test.sh
```

---

## 20. Load testing and failure recovery (Phase 15 — local Kind)

See [load-tests/README.md](../load-tests/README.md) and [load-tests/report-template.md](../load-tests/report-template.md). Uses synthetic `@example.test` recipients and `EMAIL_PROVIDER=console` only — never sends real emails and never uses AWS.

```bash
# Install pinned Locust dependencies into isolated load-tests/.venv/
./load-tests/scripts/setup.sh

# Collect point-in-time snapshot (top, HPA, KEDA, Kafka lag, PG counts/connections, Redis)
./load-tests/scripts/collect_metrics.sh

# Smoke test (10 users, 30s, JWT, all scenarios)
./load-tests/scripts/run_load_test.sh smoke

# Moderate load test (30 users, 60s, JWT, all scenarios)
./load-tests/scripts/run_load_test.sh moderate

# Compare JWT vs API-key (PBKDF2) auth overhead
LOADTEST_TAGS=api LOADTEST_AUTH_MODE=jwt ./load-tests/scripts/run_load_test.sh smoke
LOADTEST_TAGS=api LOADTEST_AUTH_MODE=apikey ./load-tests/scripts/run_load_test.sh smoke

# Stress test (100 users — guarded; stop if local resources saturate)
ALLOW_STRESS_TEST=true ./load-tests/scripts/run_load_test.sh stress

# Trigger controlled Kafka lag burst (console provider; tests KEDA scaling)
./scripts/test/generate-load.sh 180

# Non-destructive failure recovery suite (api, worker, outage, duplicate)
./load-tests/scripts/test_failure_recovery.sh all
./load-tests/scripts/test_failure_recovery.sh api
./load-tests/scripts/test_failure_recovery.sh worker
./load-tests/scripts/test_failure_recovery.sh outage
./load-tests/scripts/test_failure_recovery.sh duplicate
```

## 21. Future work

- Optional live AWS provisioning & Karpenter (requires explicit approval and cost review).
- Optional application optimizations identified in Phase 15 (see `docs/progress.md`).
