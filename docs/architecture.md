# EventFlow Architecture

## Current system architecture

Django REST authenticates users with JWT and client applications with tenant-bound API keys. Tenant membership or the key’s stored tenant resolves `request.tenant` before tenant-scoped notification views run. PostgreSQL remains the source of truth for users, memberships, hashed API keys, notifications, and transactional outbox events.

Redis-compatible Redis/Valkey supports a short-lived tenant summary count cache and an atomic per-tenant notification-create rate limiter. Redis does not store credentials, JWTs, API key plaintext, or notification content.

Phase 4 adds a single-node KRaft Kafka broker and development publisher/consumer commands. Phase 5 adds the transactional outbox (`OutboxEvent`), atomic notification + outbox creation inside one PostgreSQL transaction, and the `relay_outbox` management command that claims pending rows with `SELECT ... FOR UPDATE SKIP LOCKED`, publishes them to Kafka with retries and exponential backoff, and recovers stale `processing` claims. The notification HTTP API never publishes directly to Kafka.

```mermaid
flowchart LR
    Dashboard[React dashboard] -->|JWT + X-Tenant-ID| API[Django REST API]
    Client[Client application] -->|Tenant API key| API
    API -->|single DB transaction: Notification + OutboxEvent| DB[(PostgreSQL)]
    API -->|tenant summary count cache| Cache[(Redis / Valkey)]
    API -->|atomic create rate limit| Rate[(Redis / Valkey)]
    Relay[manage.py relay_outbox] -->|claim FOR UPDATE SKIP LOCKED| DB
    Relay -->|keyed by tenant UUID, acks=all| Kafka[(Kafka KRaft)]
    Kafka -->|explicitly committed offsets| Consumer[manage.py consume_events]
    Kafka -. Phase 6: consume .-> Workers[Notification workers]
    Workers -. Phase 6: deliver .-> SES[AWS SES]
```

Notification workers, SES delivery, dead-letter handling, and observability remain future phases.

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
- No Kafka dead-letter topic is introduced in Phase 5. Operators inspect and manually requeue failed events with `manage.py manage_outbox`. Manual requeue resets `status=pending` and `attempts=0` while preserving `id` / `payload["event_id"]`.

### At-least-once delivery and duplicates

This design provides **at-least-once publishing**, **not** exactly-once end-to-end delivery. Duplicate events can happen when:
- Kafka acknowledges an event, but the relay crashes or PostgreSQL fails before marking the row `published`. After `OUTBOX_LOCK_TIMEOUT_SECONDS`, recovery republishes the event with the same `event_id`.
- A relay pauses past its lock timeout, another relay reclaims and publishes the row, and the first relay finishes its in-flight send.

Because `event_id` stays constant across all retries, Phase 6 notification workers must be idempotent and deduplicate on `event_id`.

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

Local development uses Django, PostgreSQL, and Redis/Valkey as separate services. Docker Compose is a later phase. Kubernetes and Helm, followed by Terraform-managed AWS services such as RDS and ElastiCache, remain future work. Credentials should later come from workload secrets, not source files or Redis.

## Future notification workers and delivery flow

In Phase 6, dedicated Kafka consumer workers will consume `notification.created` events from Kafka, deduplicate using `event_id` for idempotent processing, deliver email through AWS SES, update `Notification.status` in PostgreSQL, and handle retries and dead-letter topics. No email delivery or production worker runs in Phase 5.
