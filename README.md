# EventFlow

EventFlow is a multi-tenant notification API and dashboard project built phase by phase. The backend accepts notification requests, stores them in PostgreSQL, and exposes tenant-scoped delivery status. Future phases will add asynchronous processing, email delivery, observability, and deployment automation.

**Current phase:** Phase 15 — Load Testing and Performance Optimization (local Kind + Locust), ready for developer review. Phases 0 through 14 were completed and committed (`da60e89`). See [docs/commands.md](docs/commands.md), [load-tests/README.md](load-tests/README.md), [docs/aws-deployment.md](docs/aws-deployment.md), [docs/aws-security.md](docs/aws-security.md), and [docs/aws-cost-estimation.md](docs/aws-cost-estimation.md).

## Implemented in Phase 1

- User registration with Django password hashing and validation.
- JWT access and refresh token obtain, rotation, and logout blacklisting.
- Tenant creation and membership-based tenant listing.
- Tenant API key issue, listing, and revocation. The secret is returned only at creation and only its password hash is stored.
- Tenant-scoped notification creation, listing, and detail.
- Required idempotency keys. Repeating the same request returns the existing notification; reusing a key with different content returns `409 Conflict`.
- Database-aware health endpoint and Swagger/OpenAPI documentation.

## Phase 3 Redis features

- Tenant-specific notification count summary cached in Redis/Valkey for 30 seconds by default.
- Post-commit invalidation after notification creation, update, and deletion.
- Atomic fixed-window notification creation limit, 60 per tenant per 60 seconds by default.
- PostgreSQL fallback for summary cache failures; notification creation returns `503` if Redis rate limiting is unavailable.

Notification records start in `pending`. Creating a notification atomically stores both the `Notification` and an `OutboxEvent` in PostgreSQL inside one transaction. The API never publishes directly to Kafka. `manage.py relay_outbox` publishes pending outbox rows to Kafka, and the independent worker `manage.py run_notification_worker` consumes events with durable deduplication (`NotificationDelivery`), retries transient errors using PostgreSQL scheduling, and delivers via the `console` provider (local simulation) or Amazon SES (`boto3`).

## Technology

**Implemented:** Python 3.12 (Docker/CI) / 3.14 (local), Django 6.0, Django REST Framework, PostgreSQL, psycopg 3, Simple JWT, drf-spectacular, Redis-compatible Redis/Valkey with redis-py, Apache Kafka with kafka-python, transactional outbox relay, notification workers (`console` and `boto3` Amazon SES providers), Gunicorn, Docker and Docker Compose, Kubernetes (Kind + Kustomize), Helm, HPA, KEDA, GitHub Actions CI, Jenkins pipelines, Argo CD GitOps, Prometheus, Grafana, Alertmanager, Loki, Grafana Alloy, OpenTelemetry SDK (W3C trace context propagation), Terraform (`ap-south-1` AWS modules; remote-state S3 bootstrap bucket previously provisioned, workload modules validated offline only), React 19, React Router 7, Vite 8, Tailwind CSS 4, and Vitest.

**Not yet implemented / planned later:** Kafka dead-letter queue (DLQ) topic (failed events are stored in PostgreSQL and manually requeued via `manage_outbox`), Grafana Tempo / OTLP trace exporter backend, live AWS EKS/RDS/ElastiCache/MSK/SES deployment (note: private EKS nodes require `enable_nat_gateway = true` or VPC endpoints), and Karpenter autoscaling.

## Architecture

The Django REST API authenticates a user with JWT or a notification client with a tenant-bound API key. A JWT request to a tenant-scoped endpoint must provide `X-Tenant-ID`; the API checks the user’s membership before querying or writing tenant data. An API key resolves directly to its tenant. PostgreSQL stores users, tenant memberships, API key hashes, and notification requests. Each notification is uniquely keyed by `(tenant, idempotency_key)`.

Notification creation atomically stores the `Notification` and an `OutboxEvent` in PostgreSQL inside one transaction. The independent `relay_outbox` process publishes pending events to Kafka, and `run_notification_worker` consumes them with durable deduplication and retries. See [docs/architecture.md](docs/architecture.md) for the full current and target designs.

## Local prerequisites

- Python 3.14 or a Django-supported Python version.
- PostgreSQL 14 or newer for the selected Django 6 release.
- Git and a shell.
- Docker Engine and Docker daemon access for the local Kafka KRaft container.

The inspected environment has Python 3.14.10, PostgreSQL 18.7 tools, Node.js v26.15.1, npm 12.2.3, Docker 29.10.1, and Docker Compose v5.8.1. Docker can run the standalone Kafka broker (Phase 4), the full Compose stack (Phase 7), or the local Kind Kubernetes cluster (Phases 8–9).

## Set up PostgreSQL on Arch Linux

Use an existing local PostgreSQL instance and role if one is already configured. If PostgreSQL is installed but its cluster has not been initialized, initialize it once and start the service:

```bash
sudo -iu postgres initdb -D /var/lib/postgres/data
sudo systemctl enable --now postgresql
```

If the service is already initialized, start it with `sudo systemctl start postgresql`. Create an application role and database if they do not already exist:

```bash
sudo -iu postgres createuser --pwprompt eventflow
sudo -iu postgres createdb --owner=eventflow eventflow
```

Set the role password in `backend/.env`. These commands configure only local PostgreSQL; they do not create cloud resources.

## Set up the backend

From the repository root:

```bash
cd backend
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

Generate a local Django secret with `.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(64))'` and put it in `DJANGO_SECRET_KEY` in `.env`. Set `DATABASE_NAME`, `DATABASE_USER`, `DATABASE_PASSWORD`, `DATABASE_HOST`, and `DATABASE_PORT` to match the local PostgreSQL role and database. Set `REDIS_URL` to the Redis or Valkey URL and database number. `.env` is ignored by Git; `.env.example` contains placeholders only.

Run migrations and start the development server:

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
```

The API listens at `http://127.0.0.1:8000`. Swagger UI is at `/api/docs/`; the OpenAPI document is at `/api/schema/`.

## API endpoints

| Method | Endpoint | Access |
|---|---|---|
| `POST` | `/api/auth/register/` | Public registration |
| `POST` | `/api/auth/token/` | Username and password; returns access and refresh tokens |
| `POST` | `/api/auth/token/refresh/` | Refresh token; rotates tokens |
| `POST` | `/api/auth/logout/` | JWT access token and refresh token to blacklist |
| `GET`, `POST` | `/api/tenants/` | JWT; list memberships or create a tenant and owner membership |
| `GET`, `POST` | `/api/tenants/{tenant_id}/api-keys/` | JWT for a tenant member |
| `DELETE` | `/api/tenants/{tenant_id}/api-keys/{key_id}/` | JWT for a tenant member; revokes the key |
| `GET` | `/api/notifications/summary/` | JWT plus `X-Tenant-ID`, or `X-API-Key`; cached tenant status counts |
| `POST` | `/api/notifications/` | JWT plus `X-Tenant-ID`, or `X-API-Key`; requires `Idempotency-Key`; tenant rate limit |
| `GET` | `/api/notifications/` | JWT plus `X-Tenant-ID`, or `X-API-Key`; supports `page` and `status` |
| `GET` | `/api/notifications/{notification_id}/` | JWT plus `X-Tenant-ID`, or `X-API-Key` |
| `GET` | `/api/health/` | Public; returns `503` if PostgreSQL or Redis is unavailable |

JWT uses `Authorization: Bearer <access-token>`. API keys use `X-API-Key: <key>`. Key administration endpoints accept JWT only.

## Test the backend

Run from `backend/` with the PostgreSQL connection configured in `.env`:

```bash
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test
```

Backend tests cover registration, JWT, API key authentication and revocation, tenant isolation, idempotency, notification summary caching, rate limiting, failure behavior, health, and OpenAPI. Run the current suite from `backend/` as documented in `docs/progress.md`.

## Run the dashboard locally

Start PostgreSQL and the Redis-compatible service using the Arch instructions below, then start Django using the backend instructions above. In another terminal:

```bash
cd frontend
npm install
cp .env.example .env # optional; defaults to the local Django API
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` to `http://127.0.0.1:8000`; change `DJANGO_API_ORIGIN` in the ignored `.env` if Django listens elsewhere. The frontend uses `sessionStorage` for short-lived JWT session data and keeps newly issued API key plaintext only in component memory for its one-time reveal. It does not persist API key plaintext.

Run frontend checks from `frontend/`:

```bash
npm test
npm run build
```

## Dashboard scope and known API limits

The dashboard supports registration, username/password login, tenant selection and creation, tenant API key issue/list/revocation, notification creation, status-filtered listing, pagination, details, and live status counts from the backend summary endpoint. Search currently filters the loaded page because the backend has no search parameter. The Stitch mockups show email-based login, full-name registration, tenant roles, and richer delivery metrics that the current API does not provide; the UI uses the real API contract and does not invent those values. No delivery is attempted from the dashboard.

## Redis on Arch Linux

Check before installing:

```bash
command -v valkey-server || command -v redis-server
valkey-cli ping 2>/dev/null || redis-cli ping
```

Arch replaced Redis in its official `extra` repository with Valkey, which implements the Redis protocol. If neither compatible server is installed, install Valkey and start its systemd service:

```bash
sudo pacman -S valkey
sudo systemctl enable --now valkey.service
valkey-cli ping
```

Expected response: `PONG`. Keep the service bound to loopback for local development. Set `REDIS_URL=redis://127.0.0.1:6379/0` in the ignored `backend/.env`. The final URL segment selects the Redis database. See [docs/architecture.md](docs/architecture.md) for timeouts, TTLs, rate limit, and failure behavior. Arch’s package transition is documented in the [Arch Linux Valkey announcement](https://archlinux.org/news/valkey-to-replace-redis-in-the-extra-repository/).

## Kafka on Arch Linux

Kafka runs in the official Apache image `apache/kafka:4.4.0` using a one-node KRaft configuration. Apache lists this release and image on its [official downloads page](https://kafka.apache.org/downloads/). Docker and Docker daemon access are required. For the standalone Phase 4 local broker (independent of Docker Compose), start, check, and stop it from the repository root:

```bash
./scripts/kafka-local.sh start
./scripts/kafka-local.sh status
./scripts/kafka-local.sh stop
```

The start script publishes only `127.0.0.1:9092` and creates the `notification.events` topic with three partitions. It retains the stopped container and its data for reuse. Inspect topics with:

```bash
docker exec eventflow-kafka /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server localhost:9092 --list
docker exec eventflow-kafka /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server localhost:9092 --describe --topic notification.events
```

After setting up the backend virtual environment and `.env`, use two terminals:

```bash
cd backend
.venv/bin/python manage.py consume_events
```

```bash
cd backend
.venv/bin/python manage.py publish_test_event
```

The consumer prints validated event JSON and explicitly commits the offset after handling it. Press Ctrl-C to stop it cleanly. These commands do not send email and are independent of the notification HTTP endpoint. To inspect broker records directly, use the console consumer:

```bash
docker exec -it eventflow-kafka /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server localhost:9092 --topic notification.events \
  --from-beginning --property print.key=true
```

Kafka configuration and outbox relay settings are in `backend/.env.example`.

## Transactional outbox relay (Phase 5)

Start PostgreSQL and Kafka (`./scripts/kafka-local.sh start`), then from `backend/` using `.venv/bin/python`:

```bash
# Run the outbox relay (use --once to process a single batch and exit)
.venv/bin/python manage.py relay_outbox

# Inspect pending or failed outbox events (no sensitive message content shown)
.venv/bin/python manage.py manage_outbox --status pending
.venv/bin/python manage.py manage_outbox --status failed

# Manually requeue failed events (keeps the same event_id)
.venv/bin/python manage.py manage_outbox --retry-id <outbox-uuid>
.venv/bin/python manage.py manage_outbox --retry-failed --limit 20
```

See [docs/architecture.md](docs/architecture.md) for the dual-write problem, locking (`SELECT ... FOR UPDATE SKIP LOCKED`), stale claim recovery, retry backoff, and at-least-once delivery guarantees.

## Notification workers and email delivery (Phase 6)

Run one or more independent worker processes from `backend/` using `.venv/bin/python`:

```bash
# Consume Kafka events and process due retries (default EMAIL_PROVIDER=console)
.venv/bin/python manage.py run_notification_worker

# Optional: run separate consume and retry workers
.venv/bin/python manage.py run_notification_worker --mode consume
.venv/bin/python manage.py run_notification_worker --mode retry

# Run a single retry/recovery batch and exit
.venv/bin/python manage.py run_notification_worker --mode retry --once
```

Up to 3 consumer workers can actively share the 3 partitions of `notification.events` in the same consumer group (`KAFKA_CONSUMER_GROUP`). Configure `EMAIL_PROVIDER=ses`, `AWS_REGION`, and a verified `SES_FROM_EMAIL` only when sending through Amazon SES via the AWS default credential chain. See [docs/architecture.md](docs/architecture.md) for manual offset commits, durable retries, SES sandbox requirements, and why external email delivery is at-least-once.

## Run the complete stack with Docker Compose (Phase 7)

No host installation of PostgreSQL, Redis, Kafka, Python, or Node.js is required:

```bash
cp .env.compose.example .env   # optional; customize secrets for local use
docker compose config
docker compose build
docker compose up -d
docker compose ps
```

Open `http://127.0.0.1:8080` for the React dashboard (proxying `/api/` to Gunicorn) or `http://127.0.0.1:8000/api/docs/` for Swagger UI. Stop cleanly with `docker compose down` (keeps data). Avoid `docker compose down -v` unless you intend to delete all local PostgreSQL and Kafka volumes. Full guide: [docs/docker.md](docs/docker.md).

## Run on local Kubernetes with Helm and autoscaling (Phase 9 — recommended)

The EventFlow Helm chart lives under `infrastructure/helm/eventflow/` and adds `backend` CPU HPA (`1–3` replicas at `70%` CPU with stabilization windows) plus `notification-worker` KEDA Kafka-lag scaling (`1–3` replicas matching the 3 Kafka partitions, `lagThreshold: "10"`):

```bash
./scripts/k8s-metrics.sh install     # Pinned metrics-server v0.9.2 for Kind (required for HPA / kubectl top)
./scripts/helm/install-keda.sh       # Pinned kedacore/keda 2.21.2 in namespace "keda"
./scripts/helm/install.sh            # Lint, ensure Secret, deploy Helm chart, wait until ready
./scripts/test/smoke-test.sh         # End-to-end API -> Outbox -> Kafka -> Worker check
./scripts/kubernetes/port-forward.sh # http://127.0.0.1:8080 -> svc/frontend:8080
./scripts/kubernetes/status.sh       # Nodes, pods, PVCs, Jobs, HPA, KEDA, Kafka lag, top
```

All commands (including Kustomize, Compose, cluster stop/start, logs, load generation, upgrade, rollback, and safe cleanup) are maintained in [docs/commands.md](docs/commands.md). Helm & autoscaling guide: [docs/helm-autoscaling.md](docs/helm-autoscaling.md). Kustomize guide: [docs/kubernetes.md](docs/kubernetes.md).

## Development roadmap

1. **Phase 0 — Architecture and initialization:** completed and reviewed.
2. **Phase 1 — Django REST API and PostgreSQL:** implemented and verified.
3. **Phase 2 — React dashboard:** completed and reviewed by the developer.
4. **Phase 3 — Redis:** tenant summary caching and creation rate limiting completed and verified.
5. **Phase 4 — Kafka:** local KRaft broker, versioned events, producer/consumer commands, and real-broker integration test completed and verified.
6. **Phase 5 — Transactional outbox:** completed and committed (`6fe100e`).
7. **Phase 6 — Workers and reliability:** completed and committed (`5a3de66`).
8. **Phase 7 — Docker and Compose:** completed and committed (`22875f5`).
9. **Phase 8 — Kubernetes and Kind:** completed and committed (`91d5182`).
10. **Phase 9 — Helm and autoscaling (HPA + KEDA):** completed and committed (`f144c63`).
11. **Phase 10 — CI/CD (GitHub Actions and Jenkins):** completed and committed (`a0d1f9f`, GitHub Actions CI green).
12. **Phase 11 — GitOps (Argo CD):** completed and committed (`7e9c2d7`).
13. **Phase 12 — Observability (Prometheus, Grafana, Loki, Alloy, Alertmanager, OpenTelemetry):** completed and committed (`67ca66d`).
14. **Phase 13 — Terraform & AWS Infrastructure:** completed and committed (`fd4e50b`; workload modules validated offline only, remote-state S3 bootstrap bucket was subsequently provisioned).
15. **Phase 14 — AWS Deployment & Cloud Security:** completed and committed (`da60e89`, local validation only; no active EKS/RDS/ElastiCache/MSK resources). See [docs/aws-deployment.md](docs/aws-deployment.md) and [docs/aws-security.md](docs/aws-security.md).
16. **Phase 15 — Load testing and performance optimization (Locust on local Kind):** implemented and verified locally (uncommitted for developer review); see [load-tests/README.md](load-tests/README.md) and [docs/progress.md](docs/progress.md).

See [docs/progress.md](docs/progress.md) for verified status. Do not provision AWS resources without explicit approval and a cost review.
