# Development Progress

## Current position

- **Current phase:** Phase 3 — Redis integration.
- **Last verified completed phase:** Phase 2 — React dashboard, completed and reviewed by the developer.
- **Phase 3 status:** Redis/Valkey integration implemented and tested; awaiting developer review.
- **Git:** No commit or push was made for this phase.

## Phase 3 implementation

- Configured Django’s built-in Redis cache backend using environment-based `REDIS_URL`, socket connect/read timeouts, and a bounded connection pool.
- Development settings validate the Redis URL and positive timeout, cache, pool, and rate-limit values at startup. A missing/malformed Redis URL stops development startup clearly; Redis being down after configuration leaves reads on PostgreSQL and causes notification creation to fail closed.
- Added `GET /api/notifications/summary/`. It caches tenant-scoped numeric status counts for 30 seconds by default. The React overview now calls this once and separately fetches recent notification rows.
- Centralized the summary key format as `eventflow:notification-summary:v1:tenant:<uuid>`.
- Added post-commit invalidation on notification create, update, and delete. Cache read/write failures log and fall back to PostgreSQL; invalidation failures log and leave a bounded TTL-stale summary.
- Added tenant-scoped fixed-window notification-create rate limiting with one Redis Lua `INCR` + `PEXPIRE` operation. Defaults: 60 requests per tenant per 60 seconds. Headers communicate limit/remaining; excess requests receive 429 and `Retry-After`.
- Rate limiting fails closed: Redis failure is logged and returns 503 without writing a notification. The tenant ID comes from backend authentication/authorization resolution.
- No Redis distributed lock was added because PostgreSQL uniqueness and the existing transaction already protect idempotency races.
- Replaced non-placeholder values in the tracked `.env.example` with placeholders and added Redis/rate configuration values.
- No model changes or migrations were needed.

## Redis discovery and local integration

- `/usr/bin/redis-server` and `/usr/bin/redis-cli` were present. The server identifies as Valkey 9.2.2; the default service was not reachable when first checked.
- A temporary Valkey-compatible server was started on loopback port 16379 for integration tests and returned `PONG`. A disposable PostgreSQL 18.7 cluster ran on port 55432 with its socket/data under `/tmp`.
- Both temporary services and their test data were stopped/removed after the final verification.
- Arch’s official `extra` package has transitioned from Redis to Valkey; no package installation was needed for this phase.

## Verification results

- Backend: `DATABASE_NAME=postgres DATABASE_USER=postgres DATABASE_PASSWORD= DATABASE_HOST=127.0.0.1 DATABASE_PORT=55432 REDIS_URL=redis://127.0.0.1:16379/15 EVENTFLOW_REDIS_INTEGRATION=1 DJANGO_SETTINGS_MODULE=config.settings.testing venv/bin/python manage.py test` from `backend/`: **37 tests passed**.
- The 37-test run included the existing Django regression suite, mocked cache/rate-limit failure behavior, real Redis-compatible cache storage/expiration, independent tenant buckets, and a concurrent test proving exactly 8 of 40 simultaneous calls fit an 8-request limit.
- Expected logger traces appeared in tests that deliberately simulate Redis cache and rate-limiter outages; test result was successful.
- Frontend tests/build were rerun after adding the summary API integration: **12 tests passed**, production build passed.
- Django system checks passed during the backend test run. No schema migration was generated.
- Redis unavailable failure behavior was tested with mocked connection failures. Local real Redis/Valkey was used for cache expiry and concurrency tests.

## Known limitations

- The rate limit is a fixed window that starts with the first request, not a token bucket or globally clock-aligned window.
- All credentials authenticated for a tenant share one rate budget; there is no separate per-key override.
- Cache invalidation failure cannot roll back a committed database write. The count may remain stale until the 30-second default TTL expires, and the error is logged.
- Real Redis cache tests are opt-in (`EVENTFLOW_REDIS_INTEGRATION=1`) so routine backend tests can run without Redis; routine settings use Django’s in-memory cache.
- PostgreSQL remains required for the backend. The integration run used a disposable cluster and did not change the system service.
- No distributed lock, Kafka, Celery, workers, Docker Compose, Kubernetes, or AWS resources were added.

## Next task

Developer review of Phase 3. Do not start Phase 4 (Kafka) without approval.
