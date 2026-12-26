# EventFlow

EventFlow is a multi-tenant notification API and dashboard project built phase by phase. The backend accepts notification requests, stores them in PostgreSQL, and exposes tenant-scoped delivery status. Future phases will add asynchronous processing, email delivery, observability, and deployment automation.

**Current phase:** Phase 2 — React dashboard. Phase 0 was reviewed and completed; Phase 1 backend was implemented and verified; Phase 2 implementation is ready for developer review.

## Implemented in Phase 1

- User registration with Django password hashing and validation.
- JWT access and refresh token obtain, rotation, and logout blacklisting.
- Tenant creation and membership-based tenant listing.
- Tenant API key issue, listing, and revocation. The secret is returned only at creation and only its password hash is stored.
- Tenant-scoped notification creation, listing, and detail.
- Required idempotency keys. Repeating the same request returns the existing notification; reusing a key with different content returns `409 Conflict`.
- Database-aware health endpoint and Swagger/OpenAPI documentation.

Notification records start in `pending`. The API does not send email. Kafka, Redis, background workers, and the transactional outbox are planned for later phases.

## Technology

**Implemented:** Python 3.14, Django 6.0, Django REST Framework, PostgreSQL, psycopg 3, Simple JWT, drf-spectacular, React 19, React Router 7, Vite 8, Tailwind CSS 4, and Vitest.

**Planned later:** Redis, Kafka, Docker, Kubernetes, Helm, GitHub Actions, Jenkins, Argo CD, Prometheus, Grafana, Loki, OpenTelemetry, Terraform, and AWS services including EKS, RDS, MSK, ElastiCache, and SES.

## Architecture

The Django REST API authenticates a user with JWT or a notification client with a tenant-bound API key. A JWT request to a tenant-scoped endpoint must provide `X-Tenant-ID`; the API checks the user’s membership before querying or writing tenant data. An API key resolves directly to its tenant. PostgreSQL stores users, tenant memberships, API key hashes, and notification requests. Each notification is uniquely keyed by `(tenant, idempotency_key)`.

The Phase 1 request flow stores a notification and returns its initial status. The target asynchronous architecture will add an outbox relay and Kafka workers in later phases. See [docs/architecture.md](docs/architecture.md) for the current and target designs.

## Local prerequisites

- Python 3.14 or a Django-supported Python version.
- PostgreSQL 14 or newer for the selected Django 6 release.
- Git and a shell.

The inspected environment has Python 3.14.10, PostgreSQL 18.7 tools, Node.js v26.15.1, npm 12.2.3, Docker 29.10.1, and Docker Compose v5.8.1. PostgreSQL tools are installed, but the existing server did not respond in the project environment. Docker is not needed for Phase 1.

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

Generate a local Django secret with `.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(64))'` and put it in `DJANGO_SECRET_KEY` in `.env`. Set `DATABASE_NAME`, `DATABASE_USER`, `DATABASE_PASSWORD`, `DATABASE_HOST`, and `DATABASE_PORT` to match the local PostgreSQL role and database. `.env` is ignored by Git; `.env.example` contains placeholders only.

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
| `POST` | `/api/notifications/` | JWT plus `X-Tenant-ID`, or `X-API-Key`; requires `Idempotency-Key` |
| `GET` | `/api/notifications/` | JWT plus `X-Tenant-ID`, or `X-API-Key`; supports `page` and `status` |
| `GET` | `/api/notifications/{notification_id}/` | JWT plus `X-Tenant-ID`, or `X-API-Key` |
| `GET` | `/api/health/` | Public; returns `503` if PostgreSQL is unavailable |

JWT uses `Authorization: Bearer <access-token>`. API keys use `X-API-Key: <key>`. Key administration endpoints accept JWT only.

## Test the backend

Run from `backend/` with the PostgreSQL connection configured in `.env`:

```bash
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test
```

The Phase 1 suite has 21 tests and covers registration, JWT, invalid credentials, API key authentication and revocation, tenant isolation, idempotency, health, and OpenAPI security. The suite was run successfully against PostgreSQL 18.7.

## Run the dashboard locally

Start PostgreSQL and the Django server using the backend instructions above. In another terminal:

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

The dashboard supports registration, username/password login, tenant selection and creation, tenant API key issue/list/revocation, notification creation, status-filtered listing, pagination, details, and live status counts from the backend. Search currently filters the loaded page because the backend has no search parameter. The Stitch mockups show email-based login, full-name registration, tenant roles, and richer delivery metrics that the current API does not provide; the UI uses the real API contract and does not invent those values. No delivery is attempted from the dashboard.

## Development roadmap

1. **Phase 0 — Architecture and initialization:** completed and reviewed.
2. **Phase 1 — Django REST API and PostgreSQL:** implemented and verified (21 backend tests); developer review recorded before Phase 2 work.
3. **Phase 2 — React dashboard:** implemented; 11 frontend tests and production build pass; awaiting developer review.
4. **Phase 3 — Redis:** caching, rate limiting, and suitable coordination.
5. **Phase 4 — Kafka:** local broker, topics, producers, and consumers.
6. **Phase 5 — Transactional outbox:** atomically persist events and relay them reliably.
7. **Phase 6 — Workers and reliability:** email delivery, retries, and dead-letter handling.
8. **Phase 7 — Docker and Compose.**
9. **Phases 8–9 — Kubernetes, Helm, and autoscaling.**
10. **Phases 10–12 — CI/CD, GitOps, and observability.**
11. **Phases 13–14 — Terraform and AWS infrastructure/deployment after review.**
12. **Phase 15 — Scaling and load testing.**

See [docs/progress.md](docs/progress.md) for verified status. Do not start Phase 3 until Phase 2 has been reviewed and approved.
