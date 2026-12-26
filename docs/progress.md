# Development Progress

## Current position

- **Current phase:** Phase 2 — React dashboard.
- **Last verified completed phase:** Phase 1 — Django REST API and PostgreSQL (backend suite passed; Phase 2 was started by developer direction).
- **Phase 2 status:** Implemented and tested; awaiting developer review. Phase 3 has not started.
- **Git:** No commit or push was made for Phase 2.

## Phase 0 and Phase 1 verification

Phase 0 was reviewed by the developer and recorded in commit `85fd040`. Phase 1 backend files and endpoint contracts were inspected before frontend integration. Backend suite: 21 tests passed against PostgreSQL 18.7 using a disposable local cluster under `/tmp`; the cluster was removed after testing. No real email delivery exists.

## Phase 2 implementation

- Added a React 19 + Vite 8 app with React Router 7 and Tailwind CSS 4.
- Split the dashboard into login and registration pages, an authenticated app layout, overview, notifications, notification creation, tenant management, and API key pages.
- Added shared UI, icon, status and notification components; API client services; auth and tenant contexts; and Vitest tests.
- Integrated the actual Django contract: registration takes username/email/password; token obtain uses username/password; tenant APIs use JWT; tenant-scoped notification calls send `X-Tenant-ID`; notification creation sends required `Idempotency-Key`; API key creation returns a one-time secret and revoke uses DELETE.
- JWT access/refresh data is in `sessionStorage`; refresh is attempted once on a 401. API key plaintext is held only in component memory for the one-time reveal and is never written to browser storage.
- Vite proxies `/api` to the configured `DJANGO_API_ORIGIN` (default `http://127.0.0.1:8000`).
- Stitch ZIP supplied by the developer remains in `frontend/stitch_eventflow_developer_dashboard.zip` and was used as a visual reference. The UI reuses its dark/light palette, type, spacing, sidebar, cards, forms, tables, and status treatments through separate React components.

## Phase 2 verification results

- `cd frontend && npm test`: passed, 3 test files / 11 tests.
- `cd frontend && npm run build`: passed with Vite production output.
- `cd backend && DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test`: passed, 21 tests (PostgreSQL 18.7 disposable test cluster).
- `git diff --check`: passed after final review (tracked docs plus untracked frontend files inspected separately via build/tests and source review).
- No persistent local PostgreSQL server was reachable for an authenticated interactive end-to-end browser session. The backend suite did pass against the temporary database; a persistent local service is still required to use the integrated app normally.

## Limitations and outstanding review

- Login uses username because the backend token endpoint accepts username, not email. Registration uses the backend’s username, email, password contract; it cannot save a full name.
- Backend tenant responses do not include roles or descriptions. The dashboard does not display invented values.
- Notification search filters the current loaded page because the backend supports `status` and pagination but not search.
- Status summaries use real backend counts (current returned pages), not synthetic delivery analytics. The backend does not yet deliver notifications, so new records remain pending.
- Browser-level verification with a signed-in user was blocked by the unavailable persistent PostgreSQL service. Visual implementation was reviewed against the supplied designs and unit-tested components/auth flows.
- Keep credentials in ignored local `.env` files. Do not persist API key plaintext. No Redis, Kafka, workers, Docker Compose, Kubernetes, or AWS resources were added.

## Next task

Developer review of Phase 2. Do not start Phase 3 (Redis) until approval.
