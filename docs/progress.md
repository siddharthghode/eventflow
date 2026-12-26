# Development Progress

## Current position

- **Current phase:** Phase 6 — Notification Workers, Email Delivery, Retries, and Deduplication.
- **Last verified completed phases:** Phases 0–5 completed and committed (`6fe100e` for Phase 5).
- **Phase 6 status:** Implemented and tested (unit, SES mock, PostgreSQL concurrency, and real Kafka end-to-end integration tests passed). Ready for developer review.
- **Git:** No commit or push was made for Phase 6.

## Phase 6 implementation

- Added `boto3==1.45.8` to `backend/venv` and `backend/requirements.txt`.
- Added `NotificationDelivery` model in `backend/notifications/models.py` and applied migration `notifications/migrations/0003_notificationdelivery.py` to the local `eventflow` PostgreSQL database.
  - Preserved existing `Notification.Status` (`pending`, `processing`, `delivered`, `failed`) for full API and React dashboard backward compatibility, kept separate from `OutboxEvent.Status` (`pending`, `processing`, `published`, `failed`).
  - Unique `event_id` constraint for consumer-side deduplication, nullable FKs (`notification`, `tenant`) plus indexed `notification_uuid`/`tenant_uuid` for safely recording rejected/orphan events without cross-tenant corruption.
  - Tracks `provider`, `provider_message_id`, `status`, `attempts`, `next_retry_at`, `locked_at`, `locked_by`, `delivered_at`, `last_error`, `created_at`, `updated_at`.
  - Partial indexes: `delivery_retry_poll_idx` (`status='pending'`) and `delivery_processing_lock_idx` (`status='processing'`), plus `delivery_tenant_status_idx`.
  - Registered read-only `NotificationDeliveryAdmin` in `backend/notifications/admin.py`; no public API exposes delivery rows.
- Added `backend/notifications/email_providers.py`:
  - `ConsoleEmailProvider` (`EMAIL_PROVIDER=console`, default) simulates delivery safely without sending email or logging PII.
  - `SesEmailProvider` (`EMAIL_PROVIDER=ses`) uses `boto3.client("ses", region_name=AWS_REGION)` with the AWS default credential chain, sends UTF-8 plain text + HTML-escaped HTML, stores `MessageId`, classifies transient vs. permanent `botocore` errors, and never logs credentials or recipient addresses.
- Added `backend/notifications/worker.py`:
  - `claim_delivery_for_event`: durable `event_id` deduplication with `unique(event_id)` + `SELECT ... FOR UPDATE`, notification existence check, tenant mismatch check, stale claim recovery, commits before email provider I/O.
  - `process_notification_event` & `process_kafka_record`: manual Kafka offset commits (`record.offset + 1`) only after durable persistence (`delivered`, `failed`, `pending` retry scheduled, duplicate, or invalid event); leaves offsets uncommitted for `in_progress` or `DatabaseError`; handles `CommitFailedError` rebalance gracefully.
  - `recover_stale_deliveries`, `claim_due_retries`, `process_due_retries`: PostgreSQL-backed durable retry scheduler using `SELECT ... FOR UPDATE SKIP LOCKED` with bounded exponential backoff and jitter (no long sleeps in Kafka message handlers).
  - `run_worker_loop`: supports `all`, `consume`, and `retry` modes with clean consumer close on shutdown.
- Added `backend/notifications/management/commands/run_notification_worker.py` (`--mode`, `--provider`, `--topic`, `--group-id`, `--max-attempts`, `--lock-timeout`, `--retry-batch-size`, `--retry-interval`, `--worker-id`, `--once`, graceful `SIGINT`/`SIGTERM`). Never auto-started inside Django web process.
- Added email & worker settings in `backend/config/settings/base.py`, `backend/config/settings/testing.py` (`EMAIL_PROVIDER="console"`), and `backend/.env.example`.

## Verification results

- Baseline before Phase 6 edits (temp PostgreSQL 18.7 on port `55433`): **63 passed, 3 skipped**.
- After Phase 6 edits, full suite with real PostgreSQL 18.7 + real Apache Kafka 4.4.0 (`EVENTFLOW_KAFKA_INTEGRATION=1`): **83 passed, 1 skipped** (Redis integration class skipped; Valkey not running).
- Routine suite without Kafka (`EVENTFLOW_KAFKA_INTEGRATION` unset): **80 passed, 4 skipped** (Redis, Kafka, Outbox-Kafka, and Worker-Kafka integration classes).
- Tests added:
  - `EmailProviderTests` (console no-PII, mocked SES text/HTML-escaped + `MessageId`, missing `SES_FROM_EMAIL`, transient vs. permanent error classification, unknown provider rejection).
  - `NotificationWorkerTests` (console success + cache invalidation, duplicate `event_id` & already-delivered notification dedup, notification not found, tenant mismatch, invalid/unsupported Kafka record commits offset, transient failure schedules retry + commits offset + retry poll succeeds, permanent failure, max retry exhaustion, `in_progress` leaves offset uncommitted + rebalance `CommitFailedError`, post-send DB failure leaves offset uncommitted, stale delivery recovery + exhausted stale claim, `run_notification_worker --mode retry --once`).
  - `NotificationWorkerConcurrencyTests` (`TransactionTestCase` multi-threaded race proving duplicate `event_id` is delivered strictly once).
  - `NotificationWorkerKafkaIntegrationTests` (real PostgreSQL -> outbox -> `relay_outbox_batch` -> real Kafka -> `run_worker_loop` -> `Notification.status == delivered`).
- `manage.py makemigrations --check --dry-run`, `manage.py check`, and `manage.py run_notification_worker --mode retry --once` checked.
- Frontend files were not modified (existing `pending`/`processing`/`delivered`/`failed` statuses preserved).

## Delivery guarantees and limitations

- External email delivery is **at-least-once**, not exactly-once: if SES accepts an email and the worker crashes before PostgreSQL records `delivered`, recovery cannot know whether SES already accepted the message and may send it again.
- Real AWS SES calls are untested locally without verified sender/credentials; all SES tests use mocked clients.
- No Celery, RabbitMQ, SMS, push notifications, WebSockets, Kubernetes, Helm, Terraform, or AWS resources were introduced.
- Note: `kafka-python==3.0.13` and `boto3==1.45.8` are installed in `backend/venv` (not `backend/.venv`).

## Next task

Developer review of Phase 6. Do not begin Phase 7 (Docker and Docker Compose) without approval.
