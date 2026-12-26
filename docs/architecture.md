# EventFlow Architecture

## System architecture

The intended system separates the request API from asynchronous delivery. The API handles authentication, tenant authorization, validation, and durable request creation. PostgreSQL is the source of truth for notifications and outbox records. The relay publishes committed events to Kafka, and workers consume them to deliver email through AWS SES. The dashboard reads notification and delivery status from the API.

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

This is the target design, not a diagram of already-running services. Components will be implemented in their planned phases.

## Notification request lifecycle

1. A client or dashboard submits a notification request to the API with tenant credentials and an idempotency key.
2. The API authenticates the caller, checks tenant access, validates the request, and determines whether the idempotency key has already been accepted.
3. In a single PostgreSQL transaction, the API stores the notification and a corresponding outbox event.
4. The API returns the accepted notification identifier and initial status. Delivery proceeds asynchronously.
5. The outbox relay claims committed records and publishes their events to Kafka. It marks records as published only after broker acknowledgement, using retry-safe handling for uncertain outcomes.
6. A worker consumes the event, performs delivery, and records the resulting status. The dashboard can then query the updated status through the API.

## Transactional outbox architecture

The outbox closes the gap between writing a notification to PostgreSQL and publishing a message to Kafka. If the database transaction commits, both the notification and its outbox event exist; if it rolls back, neither exists. A separate relay polls or claims unpublished rows and sends them to Kafka.

Publishing and marking a row as published cannot be one atomic transaction across PostgreSQL and Kafka. A relay crash after broker acknowledgement can therefore produce a duplicate. Events and consumers must support at-least-once delivery with stable event identifiers, idempotent processing, and safe status updates. The exact claiming and cleanup strategy will be selected during Phase 5.

## Kafka event flow

The relay publishes a versioned notification event to a notification topic. Kafka partitions provide parallel processing while preserving order within a partition. A consumer group lets workers share partitions. Events should carry a stable event ID, notification ID, tenant ID, creation time, schema version, and the minimum data needed to process the notification. Sensitive content should not be copied into events unless necessary.

The worker validates the event and uses its identifier to avoid duplicate delivery effects where possible. After handling an event, it records status in PostgreSQL. Broker acknowledgements and offset commits must follow the chosen processing semantics so a worker crash does not silently lose work.

## Retry and dead-letter handling

Transient failures, such as throttling or temporary provider errors, should be retried with bounded exponential backoff and jitter. Permanent failures should not be retried indefinitely. After the configured attempt limit, the event should be sent to a dead-letter topic with a failure reason and correlation identifiers, while the notification status records that delivery failed. Retry limits, backoff values, and operational replay procedures remain implementation decisions for Phase 6.

## Local and AWS deployment strategy

Development starts locally. The application and dependencies will first run with Docker Compose, then be deployed to a local Kind cluster using Kubernetes manifests and Helm. CI, GitOps, and observability will be added in their roadmap phases.

AWS is a later target: Terraform will define networking and managed services such as EKS, RDS, MSK, ElastiCache, and supporting storage. Workloads will use AWS identity and secrets facilities, and email will use SES. Infrastructure cost and security will be reviewed before provisioning. No AWS resources are part of Phase 0.
