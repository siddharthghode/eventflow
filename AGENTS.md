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
- Current phase: Phase 7 — Docker and Docker Compose.
- Phase 0 — Architecture and Initialization was reviewed and completed by the developer on 2026-12-26. Phases 1 through 6 were implemented, tested, verified, and committed (`5a3de66` for Phase 6) before Phase 7 began.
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

### Phase 9 — Helm and Autoscaling

- Create Helm charts.
- Parameterize application configuration.
- Implement HPA.
- Implement KEDA event-driven scaling.
- Test worker scaling under load.

### Phase 10 — CI/CD

- Implement GitHub Actions.
- Implement Jenkins pipelines.
- Run tests, linting and security checks.
- Build and publish container images.
- Automate deployments and rollback verification.

### Phase 11 — GitOps

- Install Argo CD locally.
- Create Argo CD application manifests.
- Connect the Git repository.
- Implement automated synchronization and drift detection.

### Phase 12 — Observability

- Implement Prometheus metrics.
- Implement Grafana dashboards.
- Implement Loki and Grafana Alloy.
- Implement Alertmanager.
- Implement OpenTelemetry tracing.
- Monitor notification throughput, failures, latency and infrastructure.

### Phase 13 — Terraform and AWS Infrastructure

- Create Terraform modules.
- Implement VPC, networking, EKS and ECR.
- Configure RDS, ElastiCache, MSK and S3.
- Configure Terraform state and security.
- Review infrastructure costs before provisioning.

### Phase 14 — AWS Deployment and Security

- Deploy EventFlow to EKS.
- Implement IAM and IRSA.
- Implement Secrets Manager, KMS and External Secrets.
- Implement image and infrastructure security scanning.
- Verify secure service-to-service communication.

### Phase 15 — Advanced Scaling and Load Testing

- Implement Karpenter where appropriate.
- Perform Locust load testing.
- Test worker scaling and failure recovery.
- Optimize performance and AWS costs.
- Finalize documentation and portfolio demonstration.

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

Current phase: Phase 7 — Docker and Docker Compose.

Last verified completed phases: Phases 0–6 completed and committed (`5a3de66` for Phase 6).

Phase 7 status: multi-stage non-root `backend/Dockerfile` (`eventflow-backend:local`, 370 MB, Python 3.12-slim + Gunicorn 27.0.1), multi-stage non-root `frontend/Dockerfile` (`eventflow-frontend:local`, 74.1 MB, Node 22-alpine + Nginx 1.27-alpine), `frontend/nginx.conf`, root `compose.yaml`, `.env.compose.example`, and `docs/docker.md` are implemented and verified. Full E2E flow via Nginx proxy (`http://127.0.0.1:8080/api/...`) delivered a notification through PostgreSQL → Outbox → Relay → Kafka → Notification Worker → Console email → `delivered` status. Restart persistence of PostgreSQL rows and Kafka consumer group offsets was verified. See `docs/progress.md` and `docs/docker.md`. Ready for developer review; no commit or push was made for Phase 7.

Non-Docker local dev remains supported (`backend/.env`, `backend/venv`, `./scripts/kafka-local.sh`). Inside Compose, Kafka is `kafka:9092` (host optional listener `localhost:9094`). Redis intentionally disables persistence (`--save "" --appendonly no`) because it stores only ephemeral cache (30s) and rate-limit windows (60s). `postgres_data` and `kafka_data` are persistent named volumes.

Do not begin Phase 8 until the developer reviews and approves Phase 7. No Kubernetes, Kind, Helm, Terraform, Argo CD, Celery, RabbitMQ, or AWS resources were introduced.

Next task: developer review of the Phase 7 implementation and verification.
