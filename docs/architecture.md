# EventFlow Architecture

## System architecture

Phase 1 implements the Django REST API and PostgreSQL data model. The API registers users, issues JWTs, creates tenants and owner memberships, issues tenant-bound API keys, and serves tenant-scoped notifications. JWT requests select a tenant with `X-Tenant-ID`; API keys already carry their tenant scope. Notifications begin in `pending`, and no email is sent in this phase.

The target system separates request acceptance from asynchronous delivery. PostgreSQL will hold notifications and outbox records. A relay will publish committed outbox events to Kafka, and workers will consume them and deliver email through AWS SES. The dashboard will read notification and delivery status from the API.

Redis is an optional supporting service for caching, rate limits, and distributed coordination. Prometheus, Grafana, Loki, Grafana Alloy, Alertmanager, and OpenTelemetry provide operational visibility as those phases are implemented.

```mermaid
flowchart LR
    Client[Client applications] --> API[Django REST API]
    Dashboard[React dashboard] --> API
    API -->|notification + outbox in one transaction| DB[(PostgreSQL)]
    Relay[Outbox relay] -->|reads committed records| DB
    Relay -->|publishes events| Kafka[(Kafka)]
    Kafka --> Consumer[Notification workers]
    Consumer -->|send email| SES[AWS SES]
    Consumer -->|delivery state| DB
    API -. cache / rate limit .-> Redis[(Redis)]
    Consumer -. cache / coordination .-> Redis
    API -. metrics, logs, traces .-> Obs[Observability stack]
    Relay -. metrics, logs, traces .-> Obs
    Consumer -. metrics, logs, traces .-> Obs
```

The diagram shows the target design. Django REST, PostgreSQL persistence, tenant-scoped authentication, and the health and API documentation endpoints are implemented. Redis, outbox publishing, Kafka, workers, SES delivery, and observability are planned for later phases.

## Phase 1 notification request lifecycle

1. A client submits a notification with a tenant API key, or a user submits it with a JWT and `X-Tenant-ID`, plus an `Idempotency-Key`.
2. The API authenticates the caller, resolves the tenant, and validates the recipient, subject, message, and idempotency key.
3. PostgreSQL enforces uniqueness for `(tenant, idempotency_key)`. The request body hash distinguishes an exact replay from reuse with different content.
4. A new request returns `201 Created` with a `pending` notification. An exact replay returns the existing notification with `200 OK`; a different body under the same tenant key returns `409 Conflict`.
5. Authorized clients list and retrieve notifications within their tenant. No delivery worker runs in Phase 1.

## Target asynchronous notification lifecycle

After the outbox and worker phases, the API will persist a notification and outbox event in one PostgreSQL transaction. A relay will publish committed events to Kafka, and workers will update delivery status after processing. That transaction and the relay are not implemented in Phase 1.

## Planned transactional outbox architecture (Phase 5)

The outbox closes the gap between writing a notification to PostgreSQL and publishing a message to Kafka. If the database transaction commits, both the notification and its outbox event exist; if it rolls back, neither exists. A separate relay polls or claims unpublished rows and sends them to Kafka.

Publishing and marking a row as published cannot be one atomic transaction across PostgreSQL and Kafka. A relay crash after broker acknowledgement can therefore produce a duplicate. Events and consumers must support at-least-once delivery with stable event identifiers, idempotent processing, and safe status updates. The exact claiming and cleanup strategy will be selected during Phase 5.

## Planned Kafka event flow (Phase 4 and Phase 6)

The relay publishes a versioned notification event to a notification topic. Kafka partitions provide parallel processing while preserving order within a partition. A consumer group lets workers share partitions. Events should carry a stable event ID, notification ID, tenant ID, creation time, schema version, and the minimum data needed to process the notification. Sensitive content should not be copied into events unless necessary.

The worker validates the event and uses its identifier to avoid duplicate delivery effects where possible. After handling an event, it records status in PostgreSQL. Broker acknowledgements and offset commits must follow the chosen processing semantics so a worker crash does not silently lose work.

## Planned retry and dead-letter handling (Phase 6)

Transient failures, such as throttling or temporary provider errors, should be retried with bounded exponential backoff and jitter. Permanent failures should not be retried indefinitely. After the configured attempt limit, the event should be sent to a dead-letter topic with a failure reason and correlation identifiers, while the notification status records that delivery failed. Retry limits, backoff values, and operational replay procedures remain implementation decisions for Phase 6.

## Local and AWS deployment strategy

Development starts locally. The Phase 1 API uses a local PostgreSQL service. Later, the application and dependencies will run with Docker Compose and then deploy to a local Kind cluster using Kubernetes manifests and Helm. CI, GitOps, and observability will be added in their roadmap phases.

AWS is a later target: Terraform will define networking and managed services such as EKS, RDS, MSK, ElastiCache, and supporting storage. Workloads will use AWS identity and secrets facilities, and email will use SES. Infrastructure cost and security will be reviewed before provisioning. No AWS resources are part of Phase 0.
