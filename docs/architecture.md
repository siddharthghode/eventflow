# EventFlow Architecture

## Current system architecture

Django REST authenticates users with JWT and client applications with tenant-bound API keys. Tenant membership or the key’s stored tenant resolves `request.tenant` before tenant-scoped notification views run. PostgreSQL remains the source of truth for users, memberships, hashed API keys, notifications, and transactional outbox events.

Redis-compatible Redis/Valkey supports a short-lived tenant summary count cache and an atomic per-tenant notification-create rate limiter. Redis does not store credentials, JWTs, API key plaintext, or notification content.

Phase 4 adds a single-node KRaft Kafka broker and development publisher/consumer commands. Phase 5 adds the transactional outbox (`OutboxEvent`), atomic notification + outbox creation inside one PostgreSQL transaction, and the `relay_outbox` management command that claims pending rows with `SELECT ... FOR UPDATE SKIP LOCKED`, publishes them to Kafka with retries and exponential backoff, and recovers stale `processing` claims. Phase 6 adds an independent Kafka notification worker (`manage.py run_notification_worker`), durable consumer-side deduplication and retry scheduling (`NotificationDelivery`), pluggable email providers (`console` and Amazon SES via `boto3`), and manual Kafka offset management.

```mermaid
flowchart LR
    Dashboard[React dashboard] -->|JWT + X-Tenant-ID| API[Django REST API]
    Client[Client application] -->|Tenant API key| API
    API -->|single DB transaction: Notification + OutboxEvent| DB[(PostgreSQL)]
    API -->|tenant summary count cache| Cache[(Redis / Valkey)]
    API -->|atomic create rate limit| Rate[(Redis / Valkey)]
    Relay[manage.py relay_outbox] -->|claim FOR UPDATE SKIP LOCKED| DB
    Relay -->|keyed by tenant UUID, acks=all| Kafka[(Kafka KRaft)]
    Kafka -->|consumer group, manual offsets| Worker[manage.py run_notification_worker]
    Worker -->|dedup + retry schedule + status| DB
    Worker -->|console or boto3 SES| Email[Email Provider / AWS SES]
```

Notification workers are independent processes and are never started automatically inside Django's web server. In Phase 7, the entire stack runs locally via root [compose.yaml](../compose.yaml) (see [docker.md](docker.md)). In Phase 8, the same images run on a local single-node Kind Kubernetes cluster using plain YAML manifests under [infrastructure/kubernetes/](../infrastructure/kubernetes/) (see [kubernetes.md](kubernetes.md)). In Phase 9, the deployment is packaged as a Helm chart under [infrastructure/helm/eventflow/](../infrastructure/helm/eventflow/) with `backend` CPU HPA (`1–3` replicas at `70%` CPU, `scaleUp: 0s`, `scaleDown: 60s`), `notification-worker` Kafka-lag KEDA `ScaledObject` (`1–3` replicas matching the 3 partitions, `lagThreshold: "10"`), FQDN Kafka advertised listener (`kafka.<ns>.svc.cluster.local:9092`) for cross-namespace KEDA access, `post-install,post-upgrade` migration and topic-init hooks, modular scripts under [scripts/](../scripts/), the guide in [helm-autoscaling.md](helm-autoscaling.md), and the permanent command reference in [commands.md](commands.md). Because Phase 6's `manage.py run_notification_worker` runs `--mode all`, no separate retry Deployment is needed. In Phase 10, continuous integration is defined in [.github/workflows/ci.yml](../.github/workflows/ci.yml) (`backend-ci`, `frontend-ci`, `infra-validation`), and CI/image packaging/validation is defined in [Jenkinsfile](../Jenkinsfile) with an isolated Jenkins Compose setup under [cicd/jenkins/](../cicd/jenkins/) (see [cicd.md](cicd.md)). In Phase 11, **Argo CD** ([gitops/applications/eventflow.yaml](../gitops/applications/eventflow.yaml)) becomes the authoritative GitOps deployment controller watching `main` with multi-source Helm rendering (`infrastructure/helm/eventflow` + `gitops/environments/local/values.yaml`), automated sync, self-healing, safe pruning (`Prune=false,Delete=false` on `postgres` and `kafka` StatefulSets, no cascade finalizer), and Jenkins direct deployment disabled by default (`MANUAL_HELM_OVERRIDE=false`). In Phase 12, a lightweight **observability stack** (separate from the EventFlow app Helm release, under [monitoring/](../monitoring/) and [gitops/applications/monitoring.yaml](../gitops/applications/monitoring.yaml)) adds Prometheus, Grafana (5 provisioned dashboards), Alertmanager (`local-null` receiver), Loki (`SingleBinary`), Grafana Alloy (DaemonSet log collector), `kafka-exporter`, internal `/metrics` endpoints (Gunicorn multiprocess-safe on `backend:8000`, `outbox-relay:9101`, `notification-worker:9102`), structured JSON logging with secret redaction, and lightweight OpenTelemetry W3C trace propagation across HTTP → PostgreSQL `OutboxEvent.traceparent` → Kafka headers → worker → email delivery (with Tempo documented for larger clusters). In Phase 13, **Terraform** infrastructure-as-code definitions ([terraform/](../terraform/)) define the target AWS architecture in `ap-south-1` — dedicated VPC with isolated DB subnets and optional NAT, private EKS with OIDC/IRSA and encrypted gp3 nodes, immutable ECR repositories, private RDS PostgreSQL with AWS-managed Secrets Manager passwords, TLS-encrypted ElastiCache Redis, optional MSK with IAM TLS auth, hardened S3 buckets, optional customer-managed KMS, empty Secrets Manager containers, and an S3 remote-state bootstrap using native lockfiles (`use_lockfile = true`) — validated offline only (`fmt`/`init -backend=false`/`validate`); no AWS resources have been provisioned. In Phase 14, EventFlow adds AWS EKS **deployment and security configuration** without modifying local Kind behavior: hardened multi-stage Dockerfiles with `HEALTHCHECK`, Django `config.settings.production` (`DEBUG=False`, strict `ALLOWED_HOSTS`, `DATABASE_SSLMODE=require`, TLS/HSTS/cookie hardening), Helm support for external managed services (`postgres`/`redis`/`kafka` disabled in AWS dev), IRSA `ServiceAccount`s, `PodDisruptionBudget`s, `NetworkPolicy` (`default-deny-ingress`), `seccompProfile: RuntimeDefault`, `readOnlyRootFilesystem`, `startupProbe`, AWS GitOps manifests (`gitops/applications/aws/` and `gitops/environments/aws-dev/` including External Secrets Operator `ClusterSecretStore` + AWS Load Balancer Controller ALB Ingress), Trivy CI scanning + `.trivyignore`, manual OIDC ECR publishing workflow (`.github/workflows/aws-ecr-publish.yml`), [scripts/aws/smoke-test.sh](../scripts/aws/smoke-test.sh), and guides in [aws-deployment.md](aws-deployment.md) and [aws-security.md](aws-security.md). No billable AWS resources have been created. In Phase 15, a lightweight **Locust load-testing and failure-recovery suite** ([load-tests/](../load-tests/)) benchmarks the local Kind cluster using synthetic `@example.test` traffic (`EMAIL_PROVIDER=console`), validates HPA (`backend` `1 → 3 → 1`) and KEDA (`notification-worker` `1 → 3`, `LAG=0`, zero duplicates), verifies non-destructive recovery (API/worker restarts, temporary worker outage, duplicate event replay), and documents measured bottlenecks (API-key PBKDF2 hashing overhead, `DATABASE_CONN_MAX_AGE=0`, per-batch `KafkaProducer` creation, sync Gunicorn head-of-line blocking, and single-tenant partition skew) without introducing AWS, Karpenter, or new observability platforms.

## Notification lifecycle

1. A caller submits a notification with either a tenant API key or a JWT and `X-Tenant-ID`, plus an `Idempotency-Key`.
2. Authentication and `TenantContextPermission` resolve the authorized tenant. The API ignores a caller’s tenant selector for API-key scope and rejects a JWT tenant that is not a membership.
3. A Redis Lua script atomically consumes one create-rate token for the resolved tenant. If the limit is exhausted, the API returns `429` and `Retry-After`. If Redis is unavailable, it returns `503` and does not write a notification (fail closed).
4. `create_notification_with_outbox` opens a single PostgreSQL transaction, inserts the `Notification`, and inserts its matching `OutboxEvent` (using the version 1 Kafka schema with `event_id == outbox_event.id` and `partition_key == str(tenant.id)`). If either insert fails, both roll back and no `on_commit` cache invalidation fires.
5. PostgreSQL’s unique `(tenant, idempotency_key)` constraint remains the concurrency guard. Exact request replays return the prior record (`200 OK`) without creating a duplicate notification or outbox event; reusing the key for different content returns `409`. A partial unique constraint on `("event_type", "aggregate_id")` for `notification.created` adds database-level defense against duplicate outbox rows.
6. After commit, a signal invalidates that tenant’s cached count summary. Notification responses still come from PostgreSQL.
7. Independently, `manage.py relay_outbox` polls due `pending` outbox rows, claims a batch inside a short transaction, publishes to Kafka outside any DB transaction, and marks each row `published` after broker acknowledgement.

## Transactional outbox design

### The dual-write problem

If the API writes a `Notification` to PostgreSQL and then calls Kafka directly, two failure modes arise:
- PostgreSQL commits, then Kafka is down or the API crashes before publishing — the notification exists in the database forever with no event emitted.
- Kafka receives the message, then PostgreSQL rolls back — consumers receive an event for a notification that does not exist.

A single database transaction solves this by writing both the business record (`Notification`) and the event intent (`OutboxEvent`) to PostgreSQL atomically. A separate relay process later publishes committed rows to Kafka.

### Outbox schema and privacy

`OutboxEvent` lives in the `notifications` app (`notifications_outboxevent`) and is never exposed via public HTTP APIs:
- Primary key `id` (UUID) equals `payload["event_id"]` so event IDs stay stable across every retry and manual requeue.
- `tenant` FK and `partition_key` (`str(tenant.id)`) preserve tenant isolation and per-tenant Kafka partition ordering.
- `aggregate_id` holds `notification.id`.
- `payload` uses the Phase 4 version 1 schema and excludes `recipient`, `subject`, `message`, API keys, and credentials.
- Partial indexes keep polling (`outbox_pending_poll_idx` on `status='pending'`) and stale recovery (`outbox_processing_lock_idx` on `status='processing'`) fast.
- `last_error` is sanitized (single-line, truncated, common secret patterns redacted).

### Concurrency, locking, and stale recovery

Multiple relay instances can run safely at the same time using a three-step protocol:
1. **Claim (short DB transaction):** Recover stale `processing` rows (`locked_at <= now - OUTBOX_LOCK_TIMEOUT_SECONDS`), then select due `pending` rows with `SELECT ... FOR UPDATE SKIP LOCKED`, set `status=processing`, `locked_at=now`, `locked_by=worker_id`, increment `attempts`, and commit immediately. No database locks are held during Kafka network calls.
2. **Publish (no DB transaction):** Reuse a Kafka producer for the batch, call `publish_notification_event(...)` with `acks=all`, and wait for broker acknowledgement and flush.
3. **Record outcome (short DB update with fencing):** Update `WHERE id = %s AND status = 'processing' AND locked_by = %s`. If ownership changed because a slow relay exceeded its lease, the relay logs a warning and does not overwrite the newer owner.

If a relay crashes after claiming an event, `recover_stale_processing_events` reclaims it once `locked_at` exceeds `OUTBOX_LOCK_TIMEOUT_SECONDS`. Because `attempts` is incremented on claim, repeated crash loops cannot retry indefinitely and eventually transition to `failed`.

If Kafka producer initialization itself fails, claimed rows are immediately released back to `pending` with backoff instead of waiting for the lock timeout.

### Retry strategy

- Defaults (configurable via `backend/.env`): `OUTBOX_BATCH_SIZE=25`, `OUTBOX_POLL_INTERVAL_SECONDS=1.0`, `OUTBOX_MAX_ATTEMPTS=5`, `OUTBOX_BACKOFF_BASE_SECONDS=2.0`, `OUTBOX_BACKOFF_MAX_SECONDS=60.0`, `OUTBOX_BACKOFF_JITTER_SECONDS=0.5`, `OUTBOX_LOCK_TIMEOUT_SECONDS=60.0`.
- Transient publish errors reschedule `status=pending` with exponential backoff `min(base * 2^(attempts - 1), max) + uniform(0, jitter)`.
- Exhausting `OUTBOX_MAX_ATTEMPTS` or hitting a permanent schema `EventValidationError` moves the event to `status=failed`.
- No Kafka dead-letter topic is implemented yet. Operators inspect and manually requeue failed outbox events with `manage.py manage_outbox`; manual requeue resets `status=pending` and `attempts=0` while preserving `id` / `payload["event_id"]`.

### At-least-once delivery and duplicates

This design provides **at-least-once publishing**, **not** exactly-once end-to-end delivery. Duplicate events can happen when:
- Kafka acknowledges an event, but the relay crashes or PostgreSQL fails before marking the row `published`. After `OUTBOX_LOCK_TIMEOUT_SECONDS`, recovery republishes the event with the same `event_id`.
- A relay pauses past its lock timeout, another relay reclaims and publishes the row, and the first relay finishes its in-flight send.

Because `event_id` stays constant across all retries, notification workers are idempotent and deduplicate on `event_id` via `NotificationDelivery`.

## Summary endpoint and cache

`GET /api/notifications/summary/` returns `total`, `pending`, `processing`, `delivered`, and `failed` counts. The dashboard now fetches this summary once, plus a separate first page for recent notification rows. Previously it made five paginated count calls plus the recent page request. One aggregate query replaces those five counts on cache misses, and repeat dashboard visits within the TTL avoid that aggregate query.

Cache key format:

```text
eventflow:notification-summary:v1:tenant:<tenant-uuid>
```

The key includes the tenant resolved by backend authorization. The cached value contains only numeric counts, not recipients or message content. TTL is 30 seconds by default (`NOTIFICATION_SUMMARY_CACHE_TTL`). Notification create, update, and delete schedule invalidation after the surrounding database transaction commits. If Redis cache reads or writes fail, the endpoint logs the infrastructure error and reads counts from PostgreSQL. If invalidation fails, the write remains successful, the error is logged, and TTL bounds stale counts to at most 30 seconds.

## Rate limiting

The notification create endpoint uses a Redis Lua script with `INCR` and first-use `PEXPIRE` in the same atomic execution. It implements a fixed window anchored at the first request in the window, with configurable defaults of 60 requests per 60 seconds. A key looks like:

```text
eventflow:rate-limit:v1:tenant:<authorized-tenant-uuid>:notification-create
```

All users and API keys for one tenant share the same allowance. Other tenants use independent keys. A successful response includes `X-RateLimit-Limit` and `X-RateLimit-Remaining`; a limit rejection returns `429 Too Many Requests` and `Retry-After`. Redis connection or command failures are logged and return `503 Service Unavailable` (fail closed) so Redis downtime cannot bypass the configured creation budget. Read-only notification access remains available from PostgreSQL if the summary cache fails.

DRF’s built-in cache throttle is not used because its counter update is not an atomic distributed increment for this requirement. The Lua script is the single atomic counter operation. PostgreSQL idempotency remains in place independently.

## Distributed locking

No Redis lock is implemented. PostgreSQL already enforces unique idempotency per tenant and the view recovers from a uniqueness race inside a transaction. A Redis lock would duplicate that protection while adding lease ownership and failure modes. Any future worker coordination should be evaluated against its specific database constraints and transaction semantics.

## Configuration

`backend/.env.example` lists the settings. Production configuration has no hardcoded Redis host; `REDIS_URL` is required by development settings and should be supplied by the deployment environment later.

- `REDIS_URL`: Redis/Valkey URL, including database suffix, such as local DB 0.
- `REDIS_SOCKET_CONNECT_TIMEOUT`: default 0.5 seconds.
- `REDIS_SOCKET_TIMEOUT`: default 0.5 seconds.
- `REDIS_MAX_CONNECTIONS`: default 50.
- `NOTIFICATION_SUMMARY_CACHE_TTL`: default 30 seconds.
- `NOTIFICATION_RATE_LIMIT`: default 60 per tenant.
- `NOTIFICATION_RATE_WINDOW_SECONDS`: default 60 seconds.

Django’s Redis cache backend and the rate-limit client use the configured URL and timeouts. The testing settings use an in-memory cache for deterministic unit tests; real Redis/Valkey integration tests opt in with `EVENTFLOW_REDIS_INTEGRATION=1`.

## Local setup on Arch Linux

The Redis server binary was already installed in the inspected environment, and it identifies as Valkey 9.2.2. Arch has replaced Redis in its official `extra` repository with Valkey. If a compatible server is absent:

```bash
sudo pacman -S valkey
sudo systemctl enable --now valkey.service
valkey-cli ping
```

`PONG` confirms the service is reachable. Set `REDIS_URL=redis://127.0.0.1:6379/0` in the ignored `backend/.env` for local development. Keep Redis/Valkey bound to loopback locally; do not expose it publicly.

## Manual verification

Check the server and Django health response:

```bash
valkey-cli ping
curl -i http://127.0.0.1:8000/api/health/
```

After creating a tenant notification, call the summary endpoint twice with the same tenant credentials. The response contains the same count fields; the second read is served from the tenant cache until a write or TTL expiry:

```bash
curl -i -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "X-Tenant-ID: $TENANT_ID" \
  http://127.0.0.1:8000/api/notifications/summary/
```

To observe the tenant rate limit, temporarily set `NOTIFICATION_RATE_LIMIT=2` and restart Django. Use a valid tenant API key and run three requests with distinct idempotency keys; the first two should return `201`, and the third should return `429` with `Retry-After` and `X-RateLimit-Remaining: 0`. A different authorized tenant has an independent counter. Restore the desired limit afterward.

```bash
API_KEY=replace-with-a-valid-tenant-api-key
for i in 1 2 3; do
  curl -sS -o /dev/null -w "%{http_code}\n" -X POST http://127.0.0.1:8000/api/notifications/ \
    -H "X-API-Key: $API_KEY" \
    -H "Idempotency-Key: phase3-manual-$i" \
    -H "Content-Type: application/json" \
    --data '{"recipient":"dev@example.test","subject":"Rate check","message":"Manual verification"}'
done
```

Run regular tests without a Redis service using the testing cache, then opt in to real Redis/Valkey integration tests when a local service is available:

```bash
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test
EVENTFLOW_REDIS_INTEGRATION=1 REDIS_URL=redis://127.0.0.1:6379/15 \
  DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test
```

## Deployment direction

Local development supports direct host processes (Django, PostgreSQL, Redis/Valkey, Kafka), full containerized execution via Docker Compose (Phase 7), and local Kubernetes on Kind via Kustomize (Phase 8) or Helm with HPA and KEDA autoscaling (Phase 9). Phase 10 adds GitHub Actions CI and Jenkins pipelines using immutable commit-SHA image tags. Phase 11 adopts Argo CD as the authoritative GitOps controller reconciling `kind-eventflow` from `main` (local Kind uses explicit pinned SHA tags in `gitops/environments/local/values.yaml` with `kind load docker-image`, no public registry pushes required). Observability and Terraform-managed AWS services (such as EKS, RDS, ElastiCache, and MSK) remain future work. Credentials should come from workload secrets, not source files or Redis.

## Notification workers, deduplication, and email delivery (Phase 6)

### Status separation

`Notification.Status` retains the existing API/dashboard values (`pending`, `processing`, `delivered`, `failed`) for backward compatibility. It is tracked separately from `OutboxEvent.Status` (`pending`, `processing`, `published`, `failed`) and `NotificationDelivery.Status` (`pending`, `processing`, `delivered`, `failed`):
- `OutboxEvent.status == published` means Kafka acknowledged the event.
- `NotificationDelivery` tracks each Kafka `event_id` consumed by workers, its retry schedule, claim lock, provider message ID, and sanitized error.
- `Notification.status == delivered` means the email provider accepted delivery.

### Consumer groups and running multiple workers

Workers join the configured Kafka consumer group (`KAFKA_CONSUMER_GROUP`, default `eventflow-notification-workers`). Because `notification.events` has 3 partitions, up to 3 consumer workers can actively read distinct partitions in parallel. Events are keyed by `tenant_id`, so one tenant’s events stay on the same partition in order.

`manage.py run_notification_worker` supports three modes:
- `--mode all` (default): consumes Kafka events and polls due PostgreSQL retries in the same loop.
- `--mode consume`: consumes Kafka events only.
- `--mode retry`: polls and recovers due PostgreSQL retries only (also supports `--once`).

### Consumer-side deduplication and concurrency

Every Kafka event carries a stable UUID `event_id` (`outbox.id`). Before calling an email provider, the worker runs a short PostgreSQL transaction on `NotificationDelivery`:
1. `event_id` has a database `UNIQUE` constraint and is locked with `SELECT ... FOR UPDATE` (handling concurrent `get_or_create` `IntegrityError` races).
2. If the row is already `delivered`, `failed`, or `pending` (scheduled for retry), the worker skips re-sending and commits the Kafka offset.
3. If the row is `processing` with a fresh `locked_at`, another live worker owns it; the worker skips sending and leaves the offset uncommitted.
4. If the row is `processing` with an expired `locked_at` (`<= now - NOTIFICATION_DELIVERY_LOCK_TIMEOUT_SECONDS`), the worker recovers it (reclaiming if `attempts < max_attempts`, or marking `failed` if exhausted).
5. Before sending, the worker verifies the notification exists, belongs to `event["tenant_id"]`, and is not already `delivered` (protecting against duplicate events with different `event_id`s).
6. The claim transaction commits **before** any email provider network call so no DB locks are held during SES/email I/O.

### Durable retries without blocking Kafka

The worker never sleeps for backoff inside a Kafka message handler:
- Transient provider errors (timeouts, connection errors, `Throttling`, `ServiceUnavailable`, HTTP `429`/`5xx`) move `NotificationDelivery` to `status=pending` with `next_retry_at = now + min(base * 2^(attempts - 1), max) + uniform(0, jitter)`.
- Permanent errors (`MessageRejected`, `NoCredentialsError`, missing `SES_FROM_EMAIL`, 4xx `ClientError`, notification not found, tenant mismatch) immediately mark `NotificationDelivery` (and linked `Notification`, when tenant matches) as `failed`.
- Exhausting `NOTIFICATION_MAX_ATTEMPTS` marks both `NotificationDelivery` and `Notification` as `failed`.
- A separate polling pass (`process_due_retries`) claims due rows with `SELECT ... FOR UPDATE SKIP LOCKED` and delivers them outside any DB transaction.

### Manual Kafka offset management

Automatic commits are disabled (`enable_auto_commit=False`). The worker commits `record.offset + 1` only **after** PostgreSQL durably records one of:
- `delivered`
- `failed` (permanent rejection, max attempts exhausted, or invalid/unsupported event payload)
- `pending` (retry durably scheduled in PostgreSQL — committing prevents blocking the partition while waiting for backoff)
- duplicate (`duplicate_delivered`, `duplicate_failed`, or `already_scheduled`)

Offsets are **not** committed when:
- another live worker currently holds the claim (`in_progress`), or
- PostgreSQL raises a `DatabaseError` during claim or outcome persistence.

Malformed JSON or unsupported `event_type`/`schema_version` payloads are logged safely (with a `NotificationDelivery` row recorded when a valid `event_id` is extractable) and their offsets are committed so a poison pill cannot block the consumer group indefinitely. During consumer group rebalances, `CommitFailedError` is logged and tolerated because PostgreSQL deduplicates replayed events.

### Amazon SES provider and requirements

`backend/notifications/email_providers.py` provides:
- `ConsoleEmailProvider` (`EMAIL_PROVIDER=console`, default): simulates delivery locally with a `console-<uuid>` message ID and never sends real email or logs recipient/message content.
- `SesEmailProvider` (`EMAIL_PROVIDER=ses`): uses `boto3.client("ses", region_name=AWS_REGION)` with the **AWS default credential chain** (IAM role/IRSA, `~/.aws/credentials`, or env vars), sends UTF-8 plain text and HTML-escaped HTML, stores SES `MessageId`, classifies transient vs. permanent `botocore` errors, and never logs credentials or recipient addresses.

SES prerequisites (not created automatically by this project):
- `SES_FROM_EMAIL` must be a verified email address or domain in the configured `AWS_REGION` (`ap-south-1` by default).
- While an AWS account is in the **SES sandbox**, both sender and recipient addresses must be verified, and sending limits are restricted. Request production access in AWS before sending to unverified recipients.
- In production (Phase 14), supply permissions via IAM roles / IRSA instead of static access keys.

### Why exactly-once external email delivery cannot be guaranteed

Even with transactional outbox + consumer-side deduplication, external email delivery is **at-least-once**: if Amazon SES accepts an email (`send_email` returns HTTP 200) and the worker crashes or loses PostgreSQL connectivity before committing `status=delivered`, recovery after `NOTIFICATION_DELIVERY_LOCK_TIMEOUT_SECONDS` cannot know whether SES already accepted the message and will send it again. Keeping provider message IDs and PostgreSQL deduplication minimizes duplicates, while external SMTP/SES APIs do not participate in PostgreSQL's ACID transaction.
