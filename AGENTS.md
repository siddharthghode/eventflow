# EventFlow — AI Agent Project Memory

## 1. Project Overview

EventFlow is a production-oriented distributed notification and event processing platform.

The project is designed to demonstrate both Software Engineering and DevOps Engineering skills through a single practical application.

The platform will allow organizations to register, authenticate using API keys, submit notification requests, and process them asynchronously through an event-driven architecture.

Users will be able to monitor notifications, delivery status, failures, retries, and system performance through a React dashboard.

The project must be developed phase by phase, starting locally and eventually deploying to AWS.

## 2. Current Project Position

- GitHub repository named `eventflow` has been created.
- The repository has been cloned locally.
- The developer uses Arch Linux.
- Development will take place locally first.
- Current phase: Phase 15 — Load Testing and Performance Optimization (local Kind + Locust).
- Last verified completed phases: Phases 0–14 completed and committed (`da60e89`).
- No application features or AWS resources should be assumed to exist until verified.
- Always inspect the current repository and recent Git commits before implementing anything.
- This file must be updated after completing each phase.

## 3. Project Goals

### Software Engineering Goals

- Build a production-oriented Django REST API.
- Implement multi-tenant architecture.
- Implement secure authentication and authorization.
- Implement API key authentication.
- Build a React dashboard.
- Implement PostgreSQL database models.
- Implement Redis caching and rate limiting.
- Implement Kafka event-driven processing.
- Implement the transactional outbox pattern.
- Implement asynchronous notification workers.
- Implement retries, idempotency and dead-letter queues.
- Implement email notifications using AWS SES.
- Write unit and integration tests.
- Follow clean architecture and maintainable coding practices.

### DevOps Engineering Goals

- Containerize all application services using Docker.
- Implement Docker Compose for local development.
- Deploy the application locally using Kubernetes and Kind.
- Package the application using Helm.
- Implement horizontal scaling using HPA and KEDA.
- Implement CI/CD using Jenkins and GitHub Actions.
- Implement GitOps using Argo CD.
- Implement monitoring using Prometheus and Grafana.
- Implement centralized logging using Loki and Grafana Alloy.
- Implement alerting using Alertmanager.
- Implement distributed tracing using OpenTelemetry.
- Provision AWS infrastructure using Terraform.
- Implement AWS IAM, IRSA, KMS and Secrets Manager.
- Deploy to AWS EKS.
- Implement security scanning using Trivy and Checkov.
- Perform load testing using Locust.
- Optimize infrastructure costs.

## 4. Planned Technology Stack

### Application

- Python
- Django
- Django REST Framework
- PostgreSQL
- Redis
- Apache Kafka
- React
- Vite
- Tailwind CSS
- JWT
- AWS SES

### DevOps

- Linux
- Docker
- Docker Compose
- Kubernetes
- Kind
- kubectl
- Helm
- HPA
- KEDA
- Jenkins
- GitHub Actions
- Argo CD
- Terraform
- AWS CLI

### Observability

- Prometheus
- Grafana
- Loki
- Grafana Alloy
- Alertmanager
- OpenTelemetry

### AWS

- VPC
- EC2
- EKS
- ECR
- RDS PostgreSQL
- MSK
- ElastiCache Redis
- S3
- SES
- IAM
- IRSA
- KMS
- Secrets Manager
- CloudWatch
- Karpenter

### Security and Quality

- Trivy
- SonarQube
- Checkov
- pytest
- ESLint

## 5. Target Application Architecture

Client applications and the React dashboard communicate with the Django REST API.

The Django API authenticates requests and stores notification data and outbox events in PostgreSQL using a single database transaction.

A separate outbox relay publishes events to Kafka.

Kafka consumers process notification events asynchronously.

Redis is used for caching, rate limiting and distributed locking where appropriate.

Notification workers deliver emails through AWS SES.

Failed notifications are retried using a defined retry strategy. Events that permanently fail are moved to a dead-letter topic.

Prometheus, Grafana, Loki and OpenTelemetry provide application and infrastructure observability.

Argo CD manages Kubernetes deployments using GitOps.

## 6. Repository Structure

The following is the target structure. Create directories when they become necessary rather than adding unnecessary placeholder files.

eventflow/
├── backend/
├── frontend/
├── workers/
├── infrastructure/
│   ├── docker/
│   ├── kubernetes/
│   │   └── base/
│   ├── helm/
│   │   └── eventflow/
│   ├── terraform/
│   └── ansible/
├── cicd/
│   └── jenkins/
├── gitops/
├── monitoring/
│   ├── prometheus/
│   ├── grafana/
│   └── loki/
├── scripts/
├── docs/
├── tests/
├── .github/
│   └── workflows/
├── .gitignore
├── AGENTS.md
└── README.md

## 7. Development Roadmap

### Phase 0 — Architecture and Initialization

- Inspect the cloned repository.
- Finalize project architecture.
- Initialize repository structure.
- Create README and architecture documentation.
- Configure .gitignore.
- Document local prerequisites.
- Verify Git status and project structure.

### Phase 1 — Django Backend

- Initialize Python environment.
- Create Django project.
- Configure Django REST Framework.
- Configure PostgreSQL.
- Create accounts, tenants and notifications modules.
- Implement JWT authentication.
- Implement API key authentication.
- Implement tenant isolation.
- Implement notification creation and listing APIs.
- Implement idempotency keys.
- Implement health endpoint.
- Write backend tests.

### Phase 2 — React Dashboard

- Initialize React using Vite.
- Configure Tailwind CSS.
- Build login and dashboard pages.
- Implement notification listing and status views.
- Connect frontend to Django API.
- **Verified in this repository:** Phase 2 dashboard implementation and checks are recorded in `docs/progress.md`; the developer reviewed Phase 2 before authorizing Phase 3.

### Phase 3 — Redis

- Configure Redis.
- Implement caching.
- Implement API rate limiting.
- Implement appropriate distributed locking.
- **Completed and checked by the developer:** tenant summary caching and notification creation rate limiting. No Redis lock was justified by the existing PostgreSQL idempotency constraint.

### Phase 4 — Kafka

- Configure local Kafka.
- Create notification topics.
- Implement event producers and consumers.
- Test event publishing and consumption.
- **Verified in this repository:** official Apache Kafka 4.4.0 local KRaft broker script, versioned event schema, producer/consumer management commands, unit tests, and a successful real broker integration test. The notification API does not publish to Kafka; transactional outbox work is Phase 5. Awaiting developer review.

### Phase 5 — Transactional Outbox

- Implement outbox model.
- Save notification and event atomically.
- Implement outbox relay.
- Implement reliable event publishing.
- **Verified in this repository:** `OutboxEvent` model and migration (`notifications/0002_outboxevent.py`), atomic `create_notification_with_outbox` service, `relay_outbox` and `manage_outbox` management commands, `FOR UPDATE SKIP LOCKED` claiming, stale lock recovery, exponential backoff with bounded jitter, sanitized errors, unit/concurrency tests, and real PostgreSQL + Kafka E2E test passed. See `docs/progress.md`. Ready for developer review.

### Phase 6 — Notification Workers and Reliability

- Implement Kafka consumer workers.
- Implement email delivery using AWS SES.
- Implement retry handling.
- Implement dead-letter topics.
- Implement delivery status updates.
- Test failure and recovery scenarios.
- **Verified in this repository:** `NotificationDelivery` model and migration (`notifications/0003_notificationdelivery.py`), `console` + `boto3` `ses` email providers, independent `run_notification_worker` command (`all`, `consume`, `retry` modes), durable consumer-side `event_id` deduplication, manual Kafka offset commits, PostgreSQL-scheduled retries with exponential backoff/jitter, stale claim recovery, unit/concurrency/real-Kafka E2E tests passed. See `docs/progress.md`. Ready for developer review.

### Phase 7 — Docker and Docker Compose

- Create application Dockerfiles.
- Configure Docker Compose.
- Containerize Django, React, workers, PostgreSQL, Redis and Kafka.
- Configure health checks, networks and persistent volumes.
- Verify the complete local application.
- **Verified in this repository:** multi-stage non-root `backend/Dockerfile` (Gunicorn, shared by `migrate`, `backend`, `outbox-relay`, `notification-worker`), multi-stage non-root `frontend/Dockerfile` (Nginx on `8080` with SPA fallback and `/api/` proxy), root `compose.yaml` (`postgres:16-alpine`, `redis:7-alpine`, `apache/kafka:4.4.0` KRaft, `kafka-init`, `migrate`, `backend`, `outbox-relay`, `notification-worker`, `frontend`), `.env.compose.example`, `docs/docker.md`. Full E2E, restart persistence, consumer offset durability, and full in-container test suite verified. Ready for developer review.

### Phase 8 — Kubernetes

- Install or verify Kind and kubectl.
- Create a local Kubernetes cluster.
- Create Deployments, Services and ConfigMaps.
- Configure Secrets safely.
- Deploy and test application services.
- Verify scaling and self-healing.
- **Verified in this repository:** `infrastructure/kubernetes/kind-config.yaml` and `infrastructure/kubernetes/base/` (Namespace, ConfigMap, `secret.example.yaml`, StatefulSets+PVCs for `postgres` and KRaft `kafka`, Jobs for `eventflow-migrate` and `eventflow-kafka-init`, Deployments for `redis`, `backend`, `outbox-relay`, `notification-worker`, `frontend` with K8s Nginx ConfigMap override, ClusterIP Services, Kustomize). Full E2E flow, pod deletion self-healing, and PVC persistence verified on Kind `v0.33.0` (`kindest/node:v1.37.0`). See `docs/kubernetes.md`. Ready for developer review.

### Phase 9 — Helm and Autoscaling

- Create Helm charts.
- Parameterize application configuration.
- Implement HPA.
- Implement KEDA event-driven scaling.
- Test worker scaling under load.
- **Verified in this repository:** `infrastructure/helm/eventflow/` (`Chart.yaml`, `values.yaml`, `values-local.yaml`, templates including `backend` HPA `1–3` with `behavior` stabilization windows, KEDA `ScaledObject` `1–3` matching 3 Kafka partitions, parameterized relay/worker commands, `post-install,post-upgrade` hooks, FQDN Kafka advertised listener), `docs/helm-autoscaling.md`, `docs/commands.md` permanent command reference, modular scripts under `scripts/`, `metrics-server v0.9.2`, and `kedacore/keda 2.21.2`. Base commit `5d120ec`. Re-verified live on `kind-eventflow` (2026-12-28): `helm lint`, `helm template`, smoke test (pre-upgrade and post-rollback), `helm upgrade`/`rollback` persistence (`521` rows intact), **backend CPU HPA (`1 → 2 → 3 → 2 → 1`)**, and **KEDA Kafka lag scaling (`1 → 3`, `30/10` avg lag, 3 distinct consumers across partitions `0/1/2`, `521/521` delivered with zero duplicates)**. Ready for developer review.

### Phase 10 — CI/CD

- Implement GitHub Actions.
- Implement Jenkins pipelines.
- Run tests, linting and security checks.
- Build and publish container images.
- Automate deployments and rollback verification.
- **Verified in this repository (2026-12-28):** `.github/workflows/ci.yml` (`backend-ci`, `frontend-ci`, `infra-validation`), root `Jenkinsfile` (11 stages including explicit approval gate with no bypass, immutable 12-char Git SHA tags, Kind loading, Helm upgrade, rollout checks, smoke tests, and `post` cleanup), isolated `cicd/jenkins/` (`Dockerfile` with pinned `kubectl v1.37.4`, `helm v4.3.0`, `kind v0.33.0`, `plugins.txt`, `compose.yaml`), `scripts/ci/smoke-test.sh`, `config.EVENTFLOW_DEPLOYED_COMMIT` in Helm values, `EVENTFLOW_KUBE_CONTEXT` override in `scripts/lib/common.sh`, and `docs/cicd.md`. Local validation passed (YAML, Jenkins Compose config, tool URLs, `bash -n`, `shellcheck`, immutable SHA build/verify/load, Helm rev 4 deploy, and `scripts/ci/smoke-test.sh`). GitHub-hosted Actions run and live Jenkins controller UI run remain pending manual execution. Ready for developer review.

### Phase 11 — GitOps

- Install Argo CD locally.
- Create Argo CD application manifests.
- Connect the Git repository.
- Implement automated synchronization and drift detection.
- **Verified in this repository (2026-12-28):** `scripts/gitops/{install,status,port-forward,uninstall}-argocd.sh`, `gitops/{applications/eventflow.yaml,environments/local/values.yaml,README.md}`, `Prune=false,Delete=false` annotations on `StatefulSet/postgres` and `StatefulSet/kafka`, Jenkins direct deploy disabled by default (`MANUAL_HELM_OVERRIDE=false`), GitHub Actions GitOps validation. Live Kind verification: Argo CD `v3.6.7` (`10.20.14`, `7/7` Pods `1/1 Running`), `eventflow` Application **`Synced` + `Healthy`**, self-healing (`30 → 99 → 30` in ~3s), reconciliation (`30 → 45 → 30`), PVC UIDs & `523` DB rows preserved, HPA/KEDA compatible, smoke test **PASS**. Live test used `origin/main` (`a0d1f9f`) with `f144c6346e50` Helm params until Phase 11 is pushed to GitHub. Ready for developer review.

### Phase 12 — Observability

- Implement Prometheus metrics.
- Implement Grafana dashboards.
- Implement Loki and Grafana Alloy.
- Implement Alertmanager.
- Implement OpenTelemetry tracing.
- **Verified in this repository (2026-12-28):** `backend/observability/` (Gunicorn multiprocess-safe Prometheus metrics with strict low-cardinality labels, `X-Forwarded-For` protection + Nginx `/metrics` `404`, `outbox-relay:9101` & `notification-worker:9102` metric servers, structured JSON logging with secret/PII redaction, lightweight OpenTelemetry W3C `traceparent` propagation via `OutboxEvent.traceparent` migration `0004` + Kafka headers; Tempo documented for larger clusters), `POD_IP` Downward API in `backend.yaml`/`settings/base.py`, `monitoring/` (`kustomization.yaml`, 5 provisioned Grafana dashboards, 9 Prometheus alert rules, 3 ServiceMonitors, `README.md`), `gitops/applications/monitoring.yaml` (5 separate Argo CD Applications), `gitops/environments/local/{monitoring,loki,alloy,kafka-exporter}-values.yaml`, and `scripts/monitoring/{install,status,port-forward,uninstall}.sh`. Live Kind verification: `9/9` monitoring pods `Running` (`0` restarts, `ClusterIP` only, `~1080Mi` RAM, node `8%` CPU / `35%` RAM), **5/5 EventFlow Grafana dashboards**, **9/9 alert rules (`health=ok`)**, `kafka-exporter` `up=1` (`lag=0`, `3` partitions), Alertmanager `local-null` healthy, Loki ingesting logs from all EventFlow services, Argo CD `eventflow` `Synced`+`Healthy`, smoke test **PASS**. Tests: **94/94 backend** (`6.345s`, Postgres+Redis+Kafka+observability), **12/12 frontend**, isolated Gunicorn 2-worker/relay/worker/Nginx live checks **PASS**. Ready for developer review.

### Phase 13 — Terraform and AWS Infrastructure

- Create Terraform modules.
- Implement VPC, networking, EKS and ECR.
- Configure RDS, ElastiCache, MSK and S3.
- Configure Terraform state and security.
- **Verified in this repository (2026-12-28):** Configuration & offline validation during Phase 13 (note: S3 remote-state bootstrap bucket was later provisioned; EKS/RDS/ElastiCache/MSK remain unprovisioned). Root `terraform/` (`ap-south-1` default) with `bootstrap/` (S3 remote state bucket, native lockfiles `use_lockfile = true`, no DynamoDB), 10 modules (`vpc`, `eks`, `ecr`, `rds`, `elasticache`, `msk`, `s3`, `iam`, `kms`, `secrets`), `environments/dev/`, `scripts/validate.sh`, `terraform/README.md`, `docs/aws-cost-estimation.md` (no invented prices), and `.github/workflows/ci.yml` `terraform-validation` job (`fmt`, `init -backend=false`, `validate`, `tflint`, `checkov`). Verified with `Terraform v1.17.3`: `fmt -check`, `bootstrap` `validate` (**PASS**), `environments/dev` `validate` (**PASS**), `bash -n`/`shellcheck`, secret/account-ID scan clean, `helm lint` (**PASS**), frontend **12/12** + build (**196ms**). `tflint`/`checkov` not installed locally (configured in CI). Ready for developer review.

### Phase 14 — AWS Deployment and Security

- Deploy EventFlow to EKS.
- Implement IAM and IRSA.
- Implement Secrets Manager, KMS and External Secrets.
- Implement image and infrastructure security scanning.
- **Verified in this repository (2026-12-28):** Local configuration & validation only (no active EKS/RDS/ElastiCache/MSK resources, no ECR pushes, no real emails sent). Added `gitops/applications/aws/` (`eventflow`, `external-secrets`, `load-balancer-controller`), `gitops/environments/aws-dev/` (`eventflow-values`, `monitoring-values`, `external-secrets` with `ClusterSecretStore` scoped to `eventflow`), Docker `HEALTHCHECK`s, `backend/config/settings/production.py`, optional `KAFKA_SECURITY_PROTOCOL`/`KAFKA_SASL_MECHANISM` (guarding `OAUTHBEARER` until `aws-msk-iam-sasl-signer-python` is added), Helm managed-service toggles + IRSA `ServiceAccount`s + `PDB` + `NetworkPolicy` + `seccompProfile: RuntimeDefault` + `readOnlyRootFilesystem` + `startupProbe`, Trivy CI scanning + `.trivyignore`, manual OIDC ECR workflow (`.github/workflows/aws-ecr-publish.yml`), `scripts/aws/smoke-test.sh`, `docs/aws-deployment.md`, `docs/aws-security.md`, and approval checklist in `docs/aws-cost-estimation.md`. Verified: Terraform valid, `bash -n`/`shellcheck`, Helm lint+template (local & `aws-dev`), Kustomize, YAML, **94/94 backend (`5.270s`)**, `check --deploy` (only intentional `security.W021`), **12/12 frontend + build (`285ms`)**, hardened Docker builds, and local Kind smoke test **PASS**. `trivy`/`checkov`/`tflint` not installed locally (wired into CI). Ready for developer review.

### Phase 15 — Advanced Scaling and Load Testing

- Implement Karpenter where appropriate.
- Perform Locust load testing.
- Test worker scaling and failure recovery.
- Optimize performance and AWS costs.
- Finalize documentation and portfolio demonstration.
- **Verified in this repository (2026-12-28):** Local Kind + Locust only (**no AWS, no Karpenter, no new observability tools, no real emails, zero data deleted**). Added `load-tests/` (`locustfile.py`, pinned `requirements.txt` with `locust==2.48.0`, `scenarios/{health_load,api_load,notification_load}.py`, `scripts/{setup.sh,provision_test_data.py,run_load_test.sh,collect_metrics.sh,test_failure_recovery.sh}`, `results/.gitkeep`, `report-template.md`, `README.md`), updated `.gitignore`, `docs/commands.md`, `docs/progress.md`, `docs/architecture.md`, and `README.md`. Verified: smoke (`10u/30s`, `10.40 RPS`, `0%` err, p50 `29ms`/p95 `730ms`), JWT vs API-key (`12.45` vs `4.20 RPS`, p50 `30ms` vs `1300ms` PBKDF2 overhead), moderate (`30u/60s`, `24.38 RPS`, `0%` err, p50 `180ms`/p95 `1100ms`), HPA (`backend` `1→3→2→1`), KEDA (`notification-worker` `1→3`, `30/10 avg`, `180` burst drained to `LAG=0`, `820/820/820` zero duplicates), 4/4 failure recovery (`backend` restart `8s`, worker restart `12s`, outage pause/resume `15` drained `835/835/835`, duplicate replay deduplicated `1`), backend tests (`94` found / `91` passed / `3` skipped Kafka), frontend (`12/12`, build `240ms`), Helm/Kustomize/ShellCheck **PASS**, Argo CD `Synced`+`Healthy`. Stress (`100u`) guarded & intentionally not run on single-node Kind where `postgres-0` hit `454m/500m` CPU. Ready for developer review.

## 8. Mandatory Agent Rules

1. Always inspect the existing repository before changing files.
2. Always read AGENTS.md before starting implementation.
3. Implement only the currently requested phase.
4. Never silently move to the next phase.
5. Do not replace working code without understanding it.
6. Do not introduce technologies before their planned phase unless essential.
7. Follow existing repository conventions.
8. Keep code modular, readable and maintainable.
9. Explain what each important file does.
10. Explain why each technology and configuration is used.
11. Show exact file paths.
12. Show commands compatible with Arch Linux.
13. Do not use apt or Debian-specific installation commands.
14. Run relevant tests after implementation.
15. Do not claim a feature is complete unless verified.
16. Report all errors and unresolved issues honestly.
17. Do not commit real credentials or secrets.
18. Do not create AWS resources without explicit approval.
19. Prefer local development before cloud deployment.
20. Avoid unnecessary paid infrastructure.
21. Do not perform destructive Git operations without approval.
22. Do not push to GitHub without approval.
23. Do not create unnecessary abstractions or dependencies.
24. Update README.md when implementation changes usage.
25. Update AGENTS.md after completing a phase.
26. Maintain `docs/commands.md` as the single permanent command reference during and after every phase; do not create competing command docs.

## 9. Mandatory Response Format

For every implementation phase, provide:

- Phase objective.
- Repository files inspected.
- Files created or modified.
- Architecture and implementation decisions.
- Commands to execute.
- Explanation of important code.
- Testing commands.
- Expected output.
- Actual test results.
- Errors and blockers.
- Security considerations.
- Phase completion checklist.
- Recommended Git commit message.
- Next phase, without implementing it.

## 10. Phase Completion Criteria

A phase is complete only when:

- Required implementation exists.
- Relevant tests pass.
- Required commands execute successfully.
- Documentation is updated.
- No critical unresolved errors remain.
- The implementation is consistent with the project architecture.
- The developer has reviewed the implementation.
- AGENTS.md reflects the verified current position.

## 11. Development Philosophy

This is a learning and portfolio project.

The developer wants to understand the implementation, not simply generate a large codebase.

Prefer simple, practical and production-oriented solutions.

Avoid overengineering.

Build incrementally.

Explain technical concepts in simple language, particularly Kubernetes, Kafka, Helm, Jenkins, Argo CD and AWS.

Always distinguish between:

- Implemented and tested.
- Implemented but not tested.
- Planned.
- Blocked.

## 12. Progress Tracking

Current phase: Phase 15 — Load Testing and Performance Optimization (local Kind + Locust).

Last verified completed phases: Phases 0–14 completed and committed (`da60e89`).

Phase 15 status: Local Locust load-testing suite (`load-tests/`), failure recovery checks, PostgreSQL `EXPLAIN ANALYZE` review, HPA/KEDA live verification, benchmark report template, and documentation updates (`docs/commands.md`, `docs/progress.md`, `docs/architecture.md`, `README.md`, `load-tests/README.md`) are implemented and verified locally (2026-12-28). No AWS EKS/RDS/ElastiCache/MSK resources used (only Terraform remote-state S3 bootstrap bucket exists), no Karpenter installed, no new observability tools added, no real emails sent, and no persistent data deleted. Note: No Kafka dead-letter queue (DLQ) topic is implemented (failures are tracked in PostgreSQL and requeued via `manage_outbox`).

Verified (2026-12-28): Smoke (`10u/30s`, `10.40 RPS`, `0%` err, p50 `29ms`/p95 `730ms`), JWT vs API-key (`12.45` vs `4.20 RPS`, p50 `30ms` vs `1300ms`), moderate (`30u/60s`, `24.38 RPS`, `0%` err, p50 `180ms`/p95 `1100ms`, `postgres-0` `454m/500m` CPU, Redis `~86.4%` hits), HPA `backend` **`1 → 3 → 2 → 1`**, KEDA `notification-worker` **`1 → 3`** (`30/10 avg`, `180` burst drained to `LAG=0` in `~18s`, `820/820/820` zero duplicates), 4/4 failure recovery (`backend` restart `8s`, worker restart `12s`, outage `15` drained `835/835/835`, duplicate replay dedup `1`), backend tests (`Found 94`, `Ran 91 in 3.606s`, `OK (skipped=3)`), frontend (`12/12`, build `240ms`), Helm/Kustomize/ShellCheck **PASS**, Argo CD `Synced` + `Healthy`. Stress test (`100u`) is guarded by `ALLOW_STRESS_TEST=true` and was intentionally not run on the single-node Kind cluster. Live EventFlow pods still run `f144c6346e50` (pre-Phase 12 `/metrics`).

Next task: developer review of Phase 15 (decide whether to implement measured optimizations such as `DATABASE_CONN_MAX_AGE`, persistent `KafkaProducer`, or API-key auth caching, and review before committing/pushing).
