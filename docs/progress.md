# Development Progress

## Current position

- **Current phase:** Phase 5 — Transactional Outbox Pattern.
- **Last verified completed phases:** Phases 0–4 completed and verified in prior project history.
- **Phase 5 status:** Implemented and tested (unit, PostgreSQL concurrency, and real Kafka end-to-end integration tests passed). Ready for developer review.
- **Git:** No commit or push was made for Phase 5.

## Phase 5 implementation

- Added `OutboxEvent` model in `backend/notifications/models.py` and applied migration `notifications/migrations/0002_outboxevent.py` to the local `eventflow` PostgreSQL database.
  - Fields: `id` (UUID PK matching `payload["event_id"]`), `tenant` (FK), `event_type`, `aggregate_id` (notification UUID), `topic`, `payload` (JSON v1 schema, no sensitive content), `partition_key` (`str(tenant.id)`), `status` (`pending`, `processing`, `published`, `failed`), `attempts`, `available_at`, `locked_at`, `locked_by`, `published_at`, `last_error`, `created_at`, `updated_at`.
  - Partial indexes: `outbox_pending_poll_idx` (`status='pending'`) and `outbox_processing_lock_idx` (`status='processing'`), plus `outbox_tenant_status_idx`.
  - Partial unique constraint `unique_notification_created_outbox_event` on `(event_type, aggregate_id)` for `notification.created`.
  - Read-only `OutboxEventAdmin` registered; no public REST API exposes outbox records.
- Added optional `event_id=None` keyword parameter to `create_notification_created_event` in `backend/messaging/kafka_events.py` so `OutboxEvent.id` and `payload["event_id"]` are identical and stable across retries.
- Added `backend/notifications/services.py` with `build_notification_outbox_event` and `create_notification_with_outbox`, persisting `Notification` and `OutboxEvent` in a single `transaction.atomic()` block.
- Refactored `NotificationListCreateView.post` in `backend/notifications/views.py` to call `create_notification_with_outbox`. The API never publishes directly to Kafka and preserves all existing idempotency, rate limiting, and tenant-isolation contracts.
- Added `backend/notifications/outbox.py` implementing:
  - `sanitize_error_message` (single-line, truncated, secret pattern redaction).
  - `calculate_retry_delay_seconds` (exponential backoff with cap and bounded jitter).
  - `recover_stale_processing_events` (`SELECT ... FOR UPDATE SKIP LOCKED` reclaiming expired `processing` rows to `pending` or `failed`).
  - `claim_pending_events` (`SELECT ... FOR UPDATE SKIP LOCKED`, short atomic claim transaction incrementing `attempts`, setting `locked_at`/`locked_by`, committing before Kafka I/O).
  - `mark_event_published` and `mark_event_retry_or_failed` (short DB updates fenced on `status='processing' AND locked_by=worker_id`).
  - `relay_outbox_batch` (reuses one Kafka producer per batch, releases claimed rows immediately if producer initialization fails, marks `EventValidationError` permanently failed, logs clearly on post-ack DB failure).
  - `requeue_failed_events` (manual reset to `pending` and `attempts=0`, keeping `event_id` unchanged).
- Added Django management commands:
  - `backend/notifications/management/commands/relay_outbox.py` (`--batch-size`, `--poll-interval`, `--max-attempts`, `--lock-timeout`, `--worker-id`, `--once`, graceful SIGINT/SIGTERM handling).
  - `backend/notifications/management/commands/manage_outbox.py` (`--status`, `--limit`, `--retry-failed`, `--retry-id`).
- Added configurable outbox settings to `backend/config/settings/base.py` and `backend/.env.example`.

## Verification results

- Baseline before Phase 5 edits (temporary PostgreSQL 18.7 on port 55433): **48 passed, 2 skipped** (optional Redis and Kafka integration classes).
- Note on local Python virtualenvs: `kafka-python==3.0.13` is installed in `backend/venv`, not `backend/.venv`. All Kafka and outbox commands were verified using `backend/venv/bin/python`.
- After Phase 5 edits, full suite with real PostgreSQL 18.7 + real Apache Kafka 4.4.0 (`EVENTFLOW_KAFKA_INTEGRATION=1`): **65 passed, 1 skipped** (Redis integration class skipped because Valkey was not running). Passed tests include:
  - `NotificationOutboxAPITests` (atomic creation, rollback without cache invalidation, no direct Kafka calls, idempotency replay/conflict, cross-tenant isolation, no public outbox endpoint, DB unique constraint).
  - `OutboxRelayUnitTests` (success, transient retry + error sanitization + stable `event_id`, max attempts exhaustion, manual requeue, permanent `EventValidationError`, producer init failure release, post-ack DB failure, stale processing recovery, backoff calculation, `manage_outbox` & `relay_outbox --once`).
  - `OutboxConcurrencyTests` (`TransactionTestCase` with concurrent threads proving `FOR UPDATE SKIP LOCKED` yields disjoint claims across workers).
  - `OutboxKafkaIntegrationTests` (real PostgreSQL -> outbox -> `relay_outbox_batch` -> real Kafka -> `consume_events`, asserting matching `event_id` and no sensitive content).
  - `KafkaIntegrationTests` (existing Phase 4 real broker test).
- Routine suite without Kafka (`EVENTFLOW_KAFKA_INTEGRATION` unset): **63 passed, 3 skipped** (Redis, Kafka, and Outbox-Kafka integration classes).
- `manage.py makemigrations --check --dry-run`: `No changes detected`.
- `manage.py check`: `System check identified no issues (0 silenced)`.
- `manage.py migrate notifications` on local `eventflow` PostgreSQL DB: applied `0002_outboxevent` cleanly.
- Smoke test `manage.py manage_outbox --status pending` and `manage.py relay_outbox --once` against local `eventflow` DB succeeded.
- Frontend files were not modified in Phase 5.

## Local commands

From repository root, start Kafka:

```bash
./scripts/kafka-local.sh start
```

From `backend/` (with PostgreSQL running and `backend/venv` holding `kafka-python`):

```bash
# Run relay continuously (or pass --once for a single batch)
venv/bin/python manage.py relay_outbox

# Inspect pending/failed/published outbox events
venv/bin/python manage.py manage_outbox --status pending
venv/bin/python manage.py manage_outbox --status failed

# Manually retry failed events
venv/bin/python manage.py manage_outbox --retry-id <outbox-uuid>
venv/bin/python manage.py manage_outbox --retry-failed --limit 20
```

## Delivery guarantees and limitations

- Provides **at-least-once publishing**, not exactly-once end-to-end delivery.
- If Kafka acknowledges a message and the subsequent DB update fails or loses ownership after lock expiry, the event will be republished with the same `event_id`.
- Downstream consumers (Phase 6 workers) must be idempotent and deduplicate using `event_id`.
- No dead-letter Kafka topic, Celery, Debezium, Kafka Connect, email delivery, Docker Compose, Kubernetes, or AWS resources were introduced.
- Local `eventflow` PostgreSQL user does not have `CREATEDB` privilege; automated Django tests ran against a temporary unprivileged PostgreSQL cluster on port `55433` (cleaned up afterward).

## Next task

Developer review of Phase 5, then Phase 6 (Notification Workers, AWS SES delivery, retries, and dead-letter handling). Do not begin Phase 6 without approval.
