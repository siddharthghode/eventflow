# Docker and Docker Compose Guide

This guide explains how to run the entire EventFlow platform locally using Docker Compose without installing PostgreSQL, Redis, Kafka, Python, or Node.js on the host.

## Core concepts

- **Dockerfile:** A recipe of instructions used to build a container image (e.g., [backend/Dockerfile](../backend/Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile)).
- **Docker image:** An immutable, layered filesystem snapshot built from a Dockerfile (`eventflow-backend:local`, `eventflow-frontend:local`) or pulled from a registry (`postgres:16-alpine`).
- **Container:** A running (or stopped) instance of an image with isolated processes, filesystem, and network interface.
- **Compose service:** A named role in [compose.yaml](../compose.yaml) (such as `backend`, `outbox-relay`, or `notification-worker`) specifying its image, environment, health check, dependencies, and restart policy. One image (`eventflow-backend:local`) powers four services: `migrate`, `backend`, `outbox-relay`, and `notification-worker`.
- **Docker network:** A virtual bridge network (`eventflow`) allowing services to reach each other by service name (`postgres`, `redis`, `kafka`, `backend`).
- **Docker volume:** Persistent storage managed by Docker outside container lifecycles (`postgres_data`, `kafka_data`). Data survives container restarts and recreations until you explicitly remove the volume.

## Services and image versions

| Service | Image | Role | Host Port | Persistence |
|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` | Primary relational database | None (internal) | `postgres_data` volume |
| `redis` | `redis:7-alpine` | Ephemeral summary cache (30s) & rate limit (60s) | None (internal) | Disabled intentionally (`--save "" --appendonly no`) |
| `kafka` | `apache/kafka:4.4.0` | Single-node KRaft broker (no ZooKeeper) | None (internal) | `kafka_data` volume (`/var/lib/kafka/data`) |
| `kafka-init` | `apache/kafka:4.4.0` | One-shot topic bootstrap (`notification.events`, 3 partitions) | None | N/A |
| `migrate` | `eventflow-backend:local` | One-shot `python manage.py migrate --noinput` | None | N/A |
| `backend` | `eventflow-backend:local` | Django REST API served by Gunicorn (non-root `eventflow`) | `127.0.0.1:8000` | PostgreSQL |
| `outbox-relay` | `eventflow-backend:local` | `manage.py relay_outbox` polling publisher | None | PostgreSQL / Kafka |
| `notification-worker` | `eventflow-backend:local` | `manage.py run_notification_worker` (`--mode all`) | None | PostgreSQL / Kafka |
| `frontend` | `eventflow-frontend:local` | Non-root Nginx serving Vite build & proxying `/api/` | `127.0.0.1:8080` | Stateless |

## Networking and Kafka listeners

- Inside the Compose network, services reach each other by **service name**: `postgres:5432`, `redis:6379`, `kafka:9092`, `backend:8000`.
- `localhost` inside a container always refers to **that container itself**, never another container or the host.
- Kafka configures two plaintext client listeners:
  - `INTERNAL://kafka:9092` — used by `backend`, `outbox-relay`, `notification-worker`, and `kafka-init`.
  - `EXTERNAL://localhost:9094` — reserved for optional host access if you publish `127.0.0.1:9094:9094` in a local `compose.override.yaml`.
- The browser loads the React dashboard from `http://127.0.0.1:8080`. All API calls go to `/api/...` on the same origin, and Nginx proxies them to `http://backend:8000`.

## Environment variables

Copy `.env.compose.example` to `.env` (ignored by Git) before customizing values:

```bash
cp .env.compose.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(64))'
```

Set a random `DJANGO_SECRET_KEY` and local `POSTGRES_PASSWORD` in `.env`. Keep `EMAIL_PROVIDER=console` for local Compose so no real emails are sent.

## Essential commands

Run from the repository root (`/home/archsid/git/eventflow`):

```bash
# Validate and inspect resolved Compose configuration
docker compose config

# Build backend and frontend images
docker compose build

# Start the entire stack in the background
docker compose up -d

# Check container status and health
docker compose ps

# Follow logs for all services (or one service)
docker compose logs -f
docker compose logs -f backend
docker compose logs -f outbox-relay
docker compose logs -f notification-worker

# Stop and remove containers & network (keeps volumes/data)
docker compose down
```

> **Warning:** `docker compose down -v` **permanently deletes** `postgres_data` and `kafka_data`, wiping all local users, tenants, notifications, outbox rows, delivery records, and Kafka messages/offsets. Use `docker compose down` for normal stops.

## Accessing the application

- **React Dashboard:** `http://127.0.0.1:8080`
- **Django API (via Nginx proxy):** `http://127.0.0.1:8080/api/health/`
- **Django API (direct):** `http://127.0.0.1:8000/api/health/`
- **OpenAPI / Swagger UI:** `http://127.0.0.1:8000/api/docs/`

## Running management commands and tests

```bash
# Django management commands
docker compose exec backend python manage.py showmigrations
docker compose exec backend python manage.py manage_outbox --status pending
docker compose exec backend python manage.py manage_outbox --status published
docker compose exec backend python manage.py manage_outbox --status failed
docker compose exec backend python manage.py createsuperuser

# Run backend tests (including real Postgres, Redis, and Kafka integration tests)
# Backend test files are excluded from the runtime image, so bind-mount ./backend read-only:
docker compose run --rm --no-deps \
  -v "$(pwd)/backend:/app:ro" \
  -e DJANGO_SETTINGS_MODULE=config.settings.testing \
  -e EVENTFLOW_REDIS_INTEGRATION=1 \
  -e EVENTFLOW_KAFKA_INTEGRATION=1 \
  -e REDIS_URL=redis://redis:6379/15 \
  -e KAFKA_BOOTSTRAP_SERVERS=kafka:9092 \
  backend python manage.py test
```

## Scaling and restarting workers

```bash
# Restart a single worker
docker compose restart notification-worker

# Scale notification workers across the 3 partitions of notification.events
docker compose up -d --scale notification-worker=3
docker compose ps notification-worker
```

Because `notification.events` has 3 partitions, up to 3 `notification-worker` instances actively consume distinct partitions in parallel within the `eventflow-notification-workers` consumer group.

## Inspecting persistent volumes

```bash
docker volume ls --filter name=eventflow_
docker volume inspect eventflow_postgres_data
docker volume inspect eventflow_kafka_data
```

## Safe environment reset

Only when you intentionally want a clean slate:

```bash
# 1. Stop and remove containers, network, and volumes (deletes all local Compose data!)
docker compose down -v

# 2. Rebuild and start fresh
docker compose up -d --build
```

## Troubleshooting

- **Port already in use (`8080` or `8000`):** Change `FRONTEND_PORT` or `BACKEND_PORT` in `.env`, or check the listener on Arch Linux with `ss -ltnp | grep -E ':(8000|8080)'`.
- **Database connection failure:** Check `docker compose ps postgres` and `docker compose logs postgres`. Ensure `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB` match the volume created on first boot (changing `POSTGRES_PASSWORD` later does not update an existing `postgres_data` volume).
- **Kafka advertised listener error:** Clients inside Docker must use `kafka:9092` (not `localhost:9092`). If connecting from the host, publish `127.0.0.1:9094:9094` in a local override file and use `localhost:9094`.
- **Failed migrations:** Run `docker compose logs migrate` and fix the issue, then re-run `docker compose run --rm migrate` before `docker compose up -d`.
- **Unhealthy container:** Inspect the exact health probe output with `docker inspect --format '{{json .State.Health}}' eventflow-backend-1`.
