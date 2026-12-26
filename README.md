# EventFlow

EventFlow is a learning and portfolio project for a multi-tenant notification platform. Organizations will submit notification requests through an API, and background workers will process delivery asynchronously. The project is being built incrementally, starting with local development and progressing toward AWS deployment.

## Features

Planned capabilities include:

- Tenant-aware organization accounts, authentication, and API keys.
- Notification submission and status tracking through a REST API and web dashboard.
- Reliable asynchronous processing using a transactional outbox and Kafka.
- Retries, idempotency, and dead-letter handling for failed delivery.
- Email delivery through AWS SES.
- Metrics, logs, traces, and deployment automation.

These are project goals. Application features have not been implemented yet; Phase 0 establishes the architecture and repository documentation.

## Technology stack

- **API and workers:** Python, Django REST Framework
- **Dashboard:** React, Vite, Tailwind CSS
- **Data and messaging:** PostgreSQL, Redis, Apache Kafka
- **Local and cluster deployment:** Docker, Docker Compose, Kubernetes, Kind, Helm
- **Delivery and operations:** GitHub Actions, Jenkins, Argo CD, Terraform
- **Observability:** Prometheus, Grafana, Loki, Grafana Alloy, Alertmanager, OpenTelemetry
- **AWS target:** EKS, ECR, RDS PostgreSQL, MSK, ElastiCache, S3, SES, IAM, KMS, Secrets Manager

## Architecture overview

Clients and the dashboard call the Django REST API. The API validates tenant credentials and stores a notification plus its outbox event in one PostgreSQL transaction. A separate relay publishes committed outbox events to Kafka. Consumers and workers deliver notifications, update status, and apply retry or dead-letter policy. Redis supports caching, rate limiting, and coordination where appropriate. See [docs/architecture.md](docs/architecture.md) for the component diagram and flows.

## Local prerequisites

Phase 0 needs only Git and a shell to read and edit this repository. The currently available development tools are Python 3.14.10, Node.js 26.15.1, npm 12.2.3, Docker 29.10.1, and Docker Compose v5.8.1. Docker is not required to read the documentation.

Later phases may require Python virtual environment tooling, Django dependencies, a supported Node.js release for Vite, and Docker Compose services. Kubernetes tools, Terraform, AWS CLI, and other planned tools should be installed only when their phases need them. No application dependency installation is required for Phase 0.

## Development roadmap

1. **Phase 0 — Architecture and initialization:** repository structure, architecture, prerequisites, and progress tracking.
2. **Phase 1 — Django backend:** API, authentication, tenant isolation, PostgreSQL models, and backend tests.
3. **Phase 2 — React dashboard:** login, notification views, and API integration.
4. **Phase 3 — Redis:** caching, rate limiting, and suitable coordination.
5. **Phase 4 — Kafka:** local broker, topics, producers, and consumers.
6. **Phase 5 — Transactional outbox:** atomic event records and reliable relay.
7. **Phase 6 — Workers and reliability:** email delivery, retries, dead-letter handling, and recovery tests.
8. **Phase 7 — Docker and Compose:** containerized local application and dependencies.
9. **Phases 8–9 — Kubernetes, Helm, and autoscaling:** Kind deployment, chart, HPA, and KEDA.
10. **Phases 10–12 — CI/CD, GitOps, and observability:** pipelines, Argo CD, metrics, logs, alerts, and tracing.
11. **Phases 13–14 — Terraform and AWS:** infrastructure, security, and deployment after cost and security review.
12. **Phase 15 — Scaling and load testing:** Karpenter where suitable, Locust, reliability, and cost tuning.

Progress and phase verification are recorded in [docs/progress.md](docs/progress.md) and [AGENTS.md](AGENTS.md). No later phase should begin until the current phase has been reviewed.
