# Development Progress

## Current position

- **Current phase:** Phase 7 — Docker and Docker Compose containerization.
- **Last verified completed phases:** Phases 0–6 completed and committed (`5a3de66` for Phase 6).
- **Phase 7 status:** Implemented and verified end to end (full Compose stack, Nginx SPA + `/api/` proxy, non-root containers, health checks, restart/recreation persistence, worker scaling, and **86/86** backend tests inside Compose against real PostgreSQL, Redis, and Kafka). Ready for developer review.
- **Git:** No commit or push was made for Phase 7.

## Phase 7 implementation

- Added `gunicorn==27.0.1` to `backend/requirements.txt`.
- Made `DEBUG` configurable via `DJANGO_DEBUG` in `backend/config/settings/development.py` (defaulting to `true` for non-Docker local dev, set to `false` in Compose) and added `STATIC_ROOT = BASE_DIR / "staticfiles"` in `backend/config/settings/base.py`.
- Added multi-stage non-root `backend/Dockerfile` (`python:3.12-slim` → `eventflow-backend:local`, 370 MB, UID/GID 1000 `eventflow`, Gunicorn default command, shared across `migrate`, `backend`, `outbox-relay`, and `notification-worker`) and `backend/.dockerignore`.
- Added multi-stage non-root `frontend/Dockerfile` (`node:22-alpine` → `nginx:1.27-alpine`, `eventflow-frontend:local`, 74.1 MB, user `nginx` listening on `8080`), `frontend/nginx.conf` (SPA fallback, `/healthz`, dynamic DNS resolver proxying `/api/` to `http://backend:8000`), and `frontend/.dockerignore`.
- Added root `compose.yaml` with user-defined bridge network `eventflow` and persistent named volumes `postgres_data` and `kafka_data`:
  - `postgres` (`postgres:16-alpine`), internal only, `pg_isready` health check.
  - `redis` (`redis:7-alpine`), internal only, `--save "" --appendonly no` (matches ephemeral 30s cache + 60s rate-limit role), `redis-cli ping` health check.
  - `kafka` (`apache/kafka:4.4.0`), single-node KRaft, dual listeners (`INTERNAL://kafka:9092`, `EXTERNAL://localhost:9094`), `kafka_data:/var/lib/kafka/data`, internal only, API-versions health check.
  - `kafka-init` (`apache/kafka:4.4.0`), one-shot idempotent topic creation (`notification.events`, 3 partitions).
  - `migrate` (`eventflow-backend:local`), one-shot `python manage.py migrate --noinput` gated on healthy `postgres` so no services race migrations.
  - `backend` (`eventflow-backend:local`), Gunicorn on `127.0.0.1:8000:8000`, `/api/health/` Python probe.
  - `outbox-relay` (`eventflow-backend:local`), `python manage.py relay_outbox`.
  - `notification-worker` (`eventflow-backend:local`), `python manage.py run_notification_worker` (`--mode all`, scalable without `container_name`).
  - `frontend` (`eventflow-frontend:local`), Nginx on `127.0.0.1:8080:8080`, `/healthz` probe.
- Added `.env.compose.example` and `docs/docker.md`; updated `README.md`, `docs/architecture.md`, and `AGENTS.md`.

## Verification results

- Baseline before Phase 7 edits: Frontend **12/12** passed; backend unit subset **19/19** passed.
- `docker compose config --quiet`: passed.
- `docker compose build`: built `eventflow-backend:local` (370 MB) and `eventflow-frontend:local` (74.1 MB) cleanly.
- `docker compose up -d`: all dependencies (`postgres`, `redis`, `kafka`, `kafka-init`, `migrate`, `backend`, `outbox-relay`, `notification-worker`, `frontend`) started in order and became healthy (`migrate` and `kafka-init` exited `0`).
- Non-root user check: `backend`, `outbox-relay`, `notification-worker` run as `eventflow`; `frontend` runs as `nginx`; `kafka` runs as `appuser`.
- Nginx checks: `/healthz` → `ok`; `/api/health/` → `{"status": "ok", "database": "ok", "redis": "ok"}`; `/notifications` SPA fallback → HTTP `200`.
- Full E2E flow via `http://127.0.0.1:8080/api/`: registered user → JWT → created tenant → issued API key → created notification (`pending`) → outbox event `published` (`attempts=1`) → Kafka → worker → `NotificationDelivery` `delivered` (`console-...`, `attempts=1`) → `Notification.status == "delivered"` and summary `delivered=1`.
- Restart persistence check: restarted `postgres`, `kafka`, `backend`, `outbox-relay`, and `notification-worker`; DB counts (`1` notification, `1` published outbox event, `1` delivered record) and Kafka consumer group offset (`CURRENT-OFFSET=1`, `LAG=0`) persisted cleanly.
- Full backend test suite inside Compose container (read-only bind mount of `./backend` against real Compose PostgreSQL 16, Redis 7, and Kafka 4.4.0 with `EVENTFLOW_REDIS_INTEGRATION=1` and `EVENTFLOW_KAFKA_INTEGRATION=1`): **86 passed, 0 skipped**.
- Frontend tests: **12 passed** (Vitest) and Vite production build succeeded inside `frontend/Dockerfile`.
- Note on `notification-worker` startup vs Kafka restart: if Kafka restarts concurrently, the worker exits on `KafkaConnectionError`/`KafkaTimeoutError` and `restart: unless-stopped` reconnects cleanly once Kafka is ready.

## Known limitations

- Single-node Kafka (`replication-factor=1`) provides no broker replication durability.
- Compose uses local placeholder defaults (`EMAIL_PROVIDER=console`, plaintext Kafka internal listener, HTTP only); not production TLS/secret configuration.
- `backend/requirements.txt` now pins `gunicorn==27.0.1` for the container image; non-Docker local dev still uses `manage.py runserver`.
- Django admin static files are not served by Gunicorn when `DJANGO_DEBUG=false` (Swagger UI `/api/docs/` uses CDN assets; React dashboard is served by Nginx).
- No Kubernetes, Kind, Helm, Terraform, Argo CD, or AWS resources were introduced.

## Next task

Developer review of Phase 7. Do not begin Phase 8 (Kubernetes and Kind) without approval.
