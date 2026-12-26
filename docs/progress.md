# Development Progress

## Current position

- **Current phase:** Phase 1 — Django REST API and PostgreSQL.
- **Last verified completed phase:** Phase 0 — Architecture and Initialization; the developer reviewed it and it is recorded in commit `85fd040`.
- **Phase 1 status:** Implemented and tested; awaiting developer review before the phase is marked complete.
- **Application behavior:** Registration, JWT authentication, tenant membership, hashed tenant API keys, tenant-scoped notifications, idempotent creation, health check, and OpenAPI/Swagger are implemented. No real email delivery is performed.

## Phase 0 verification

- The project structure, README, architecture overview, Mermaid diagram, and ignore rules were created and reviewed.
- Python, Node.js, npm, Docker, and Docker Compose versions were recorded.
- The developer confirmed review and Phase 0 was committed as `85fd040`.

## Phase 1 implementation and verification

- Backend environment: Python 3.14.10 virtual environment at `backend/.venv` (ignored by Git).
- Installed packages: Django 6.0.11, Django REST Framework 3.17.2, Simple JWT 5.5.1, drf-spectacular 0.29.0, psycopg 3.3.11, and python-dotenv 1.2.5.
- Database: PostgreSQL 18.7. The existing service did not respond on the default socket and its data directory was inaccessible. A disposable PostgreSQL cluster under `/tmp` was used for migrations and tests, then stopped and removed; no system service or AWS resource was changed.
- `manage.py check`: passed with no issues.
- `manage.py makemigrations --check --dry-run`: passed; no model changes are missing migrations.
- `manage.py migrate --noinput`: passed against the disposable PostgreSQL database.
- `manage.py test`: passed, 21 tests, 0 failures. Run from `backend/` so Django discovers the app test modules.
- Test coverage includes registration/password hashing, JWT obtain/refresh/logout, invalid login, tenant creation and membership, tenant-scoped access, API key issue/hash/revocation/authentication, invalid credentials, notification creation/detail/listing, idempotency/reuse conflict, health, and OpenAPI schema security.
- OpenAPI output distinguishes JWT-only tenant/key administration from JWT or API-key notification access.

## Outstanding setup and review

- A persistent local PostgreSQL server is not currently reachable in this environment. Configure the existing Arch PostgreSQL service and set local values in the ignored `backend/.env` before using `runserver`.
- Docker daemon access was denied in the earlier Phase 0 inspection. Docker is not part of Phase 1.
- Developer review of Phase 1 remains pending. Do not begin Phase 2 until review and approval.
