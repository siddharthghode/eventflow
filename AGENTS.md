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
- Current phase: Phase 3 — Redis integration.
- Phase 0 — Architecture and Initialization was reviewed and completed by the developer on 2026-12-26. Phase 1 backend was implemented and verified. Phase 2 was completed and reviewed by the developer before Phase 3 began.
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
- **Verified in this repository:** tenant summary caching and notification creation rate limiting are implemented; see `docs/progress.md`. No Redis lock was justified by the existing PostgreSQL idempotency constraint. Awaiting developer review; Phase 4 is not started.

### Phase 4 — Kafka

- Configure local Kafka.
- Create notification topics.
- Implement event producers and consumers.
- Test event publishing and consumption.

### Phase 5 — Transactional Outbox

- Implement outbox model.
- Save notification and event atomically.
- Implement outbox relay.
- Implement reliable event publishing.

### Phase 6 — Notification Workers and Reliability

- Implement Kafka consumer workers.
- Implement email delivery using AWS SES.
- Implement retry handling.
- Implement dead-letter topics.
- Implement delivery status updates.
- Test failure and recovery scenarios.

### Phase 7 — Docker and Docker Compose

- Create application Dockerfiles.
- Configure Docker Compose.
- Containerize Django, React, workers, PostgreSQL, Redis and Kafka.
- Configure health checks, networks and persistent volumes.
- Verify the complete local application.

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

Current phase: Phase 3 — Redis integration.

Last verified completed phase: Phase 2 — React dashboard (developer completed/reviewed). Phase 0 review is recorded in commit `85fd040`; Phase 1 backend was verified before Phase 2.

Phase 3 status: tenant-scoped notification summary caching and atomic per-tenant notification-create rate limiting are implemented. Backend tests passed (37, including opt-in real Redis-compatible integration tests); frontend tests passed (12) and production build passed. Details are in `docs/progress.md`. No commit or push was made for Phase 3.

Redis discovery: Redis server/CLI binaries are present and identify as Valkey 9.2.2. The default local service was not running/reachable at inspection. A temporary loopback Valkey-compatible service and disposable PostgreSQL cluster were used for integration/regression tests and then stopped/removed.

Redis outage behavior: summary reads fall back to PostgreSQL and log cache errors; summary invalidation errors are logged and bounded by the 30-second default TTL. Notification creation fails closed with HTTP 503 if the atomic rate limiter is unavailable. PostgreSQL remains the source of truth and enforces notification idempotency. No Redis lock was added because the existing database uniqueness constraint resolves that concurrency case.

No Kafka, Celery, workers, Docker Compose, Kubernetes, or AWS resources were introduced. Do not begin Phase 4 until the developer reviews and approves Phase 3.

Next task: developer review of Phase 3 implementation and verification.
