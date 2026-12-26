# Development Progress

## Current position

- **Current phase:** Phase 4 — Apache Kafka integration.
- **Last verified completed phase:** Phase 3 — Redis integration, completed and checked by the developer.
- **Phase 4 status:** Implemented and tested, awaiting developer review.
- **Git:** No commit or push was made for Phase 4.

## Phase 4 implementation

- Added `backend/messaging/kafka_events.py` with strict version 1 event validation, JSON serialization/deserialization, and a notification-created event builder.
- Added `backend/messaging/kafka_client.py` with producer/consumer construction, synchronous broker acknowledgement, flushing/closing, structured logs, validation, handler execution, and explicit per-record offset commits.
- Added `publish_test_event` and `consume_events` Django management commands. The producer command emits a safe sample event without querying or modifying PostgreSQL. The consumer command prints validated JSON and exits cleanly on SIGINT/SIGTERM.
- Added `scripts/kafka-local.sh` for a single-node KRaft broker using the official Apache image `apache/kafka:4.4.0`. It binds only to loopback, waits for readiness, and creates a three-partition `notification.events` topic. It supports `start`, `stop`, and `status`; it is not Docker Compose.
- Added Kafka environment configuration to `backend/.env.example`, including bootstrap servers, topic, group, client ID, request/bootstrap/delivery timeouts, and consumer poll timeout.
- Added `kafka-python==3.0.13` to backend dependencies.
- The existing notification HTTP API was not changed to publish events. PostgreSQL notification creation and Kafka publication remain separate. Phase 5 transactional outbox work is required to make that delivery reliable.
- Partition key is tenant UUID, keeping a tenant’s events on the same partition under the current partition layout. Event payloads exclude recipient, subject, message, credentials, and API keys.

## Event schema version 1

`notification.created` contains `event_id` (UUID), `event_type`, `schema_version`, timezone-aware `occurred_at`, `tenant_id` (UUID), `notification_id` (the notification UUID primary key), and `channel` (`email`). The event has no delivery content. Unsupported schema versions, unknown fields, malformed JSON, invalid UUIDs, and timezone-naive timestamps fail validation.

## Kafka and local environment

- Apache Kafka image: `apache/kafka:4.4.0`, KRaft combined broker/controller, no ZooKeeper.
- Python client: `kafka-python 3.0.13`.
- Local bootstrap server: `localhost:9092`.
- Topic: `notification.events`, three partitions, replication factor one.
- Consumer group: `eventflow-notification-workers`.
- Docker CLI 29.10.1 and daemon 29.10.2 were available for the test run with elevated daemon access. A non-elevated `docker info` check returned permission denied, so the script reports daemon access failures explicitly. No Compose file, Kubernetes setup, AWS service, or Kafka companion service was created.

## Verification results

- Existing backend tests before Phase 4 edits: 34 passed, one optional Redis integration class skipped when not opted in.
- Final backend suite: **52 tests passed**, with real PostgreSQL 18.7, real Redis-compatible Valkey 9.2.2, and the official Kafka 4.4.0 KRaft container. This includes the optional Kafka publish/consume integration test and Phase 3 Redis integration coverage.
- Actual management command workflow passed: `manage.py consume_events` received and printed the event sent by `manage.py publish_test_event`; Ctrl-C stopped the consumer cleanly.
- `manage.py check`: passed under development settings.
- `manage.py makemigrations --check --dry-run`: passed; no migrations needed.
- Frontend suite: **12 tests passed**; Vite production build passed.
- The local Kafka container was started by `scripts/kafka-local.sh` and stopped after integration verification. Its stopped named container and local data are retained for later use.

Full integration test command, from `backend/` (PostgreSQL, Valkey, and Kafka running):

```bash
DATABASE_NAME=postgres DATABASE_USER=postgres DATABASE_PASSWORD= \
DATABASE_HOST=127.0.0.1 DATABASE_PORT=55433 \
REDIS_URL=redis://127.0.0.1:16379/15 EVENTFLOW_REDIS_INTEGRATION=1 \
KAFKA_BOOTSTRAP_SERVERS=localhost:9092 EVENTFLOW_KAFKA_INTEGRATION=1 \
DJANGO_SETTINGS_MODULE=config.settings.testing \
  venv/bin/python manage.py test
```

The temporary ports/database settings above were used only for the integration test and should not replace a developer’s normal `.env` configuration.

The complete suite was also run with `EVENTFLOW_KAFKA_INTEGRATION` unset and no Kafka broker running: **48 passed, 2 optional integration classes skipped** (Kafka and Redis), confirming routine tests do not require Kafka.

## Delivery guarantees and limitations

- Producer sends with `acks=all`, waits for the delivery future, flushes, and closes owned producers. In this single-broker setup, the acknowledgement is still from one broker; it does not provide replicated durability.
- The consumer disables automatic commits and commits the next offset only after its handler succeeds. A crash after handling but before commit can replay an event. No exactly-once guarantee is claimed.
- Invalid events or handler errors remain uncommitted and stop the basic consumer so operators can inspect the record. There is no retry scheduler, dead-letter topic, email delivery, or production worker in Phase 4.
- The test publisher is not wired into HTTP notification creation. No atomic database-to-Kafka guarantee exists until Phase 5’s transactional outbox.
- Increasing topic partitions may remap tenant keys and affect ordering; partition expansion needs review.
- Routine backend tests run without Kafka. Real broker coverage is opt-in with `EVENTFLOW_KAFKA_INTEGRATION=1`.

## Next task

Developer review of Phase 4. Do not begin Phase 5 (Transactional Outbox) without approval.
