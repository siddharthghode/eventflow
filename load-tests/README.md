# EventFlow Load Testing (Phase 15)

Lightweight Locust load-testing suite targeting the local Kind Kubernetes cluster (`kind-eventflow`). Uses only synthetic `@example.test` recipients and `EMAIL_PROVIDER=console` — **never sends real emails** and **never uses AWS**.

## Structure

```text
load-tests/
├── locustfile.py                # Entrypoint combining all user classes & tags
├── requirements.txt             # Pinned compatible Locust dependencies
├── scenarios/
│   ├── __init__.py
│   ├── health_load.py           # GET /api/health/ (and optional /healthz)
│   ├── api_load.py              # TenantPool, JWT/API-key auth, summary/list/filter/detail
│   └── notification_load.py     # POST create, status polling, 200 replay & 409 conflict checks
├── scripts/
│   ├── setup.sh                 # Creates load-tests/.venv & installs pinned deps
│   ├── provision_test_data.py   # Creates isolated synthetic tenants (chmod 0600, gitignored)
│   ├── run_load_test.sh         # Headless runner (smoke / moderate / stress presets + CSV/HTML)
│   ├── collect_metrics.sh       # Snapshot: top, HPA, KEDA, Kafka lag, PG, Redis
│   └── test_failure_recovery.sh # Non-destructive API/worker restart, outage & dedup tests
├── results/
│   └── .gitkeep                 # Generated CSV/HTML/JSON artifacts are gitignored
├── report-template.md           # Template for recording real benchmark results
└── README.md
```

## Setup (Arch Linux)

```bash
./load-tests/scripts/setup.sh
```

Dependencies are isolated in `load-tests/.venv/` (gitignored) so `backend/requirements.txt` stays clean.

## Key concepts

- **Load testing:** Measuring system behavior under expected concurrent user traffic (e.g., 5–50 users) to verify latency, throughput, error rate, and autoscaling.
- **Stress testing:** Deliberately pushing traffic above normal capacity (e.g., 100 users) to find saturation points and failure modes. Run only when local CPU/RAM permit.
- **Throughput (RPS):** Requests per second completed by the API (or notifications delivered per second by the worker pipeline).
- **Latency & percentiles:** Average response time hides tail slowness. **Median (p50)** is the typical user experience; **p95** means 95% of requests completed faster than that value; **p99** exposes rare slow outliers (e.g., GC pauses, DB locks, CPU throttling, cold connections).
- **Horizontal autoscaling:** Kubernetes HPA scales `Deployment/backend` (`1–3` replicas at `70%` CPU). KEDA scales `Deployment/notification-worker` (`1–3` replicas matching the `3` Kafka partitions) based on Kafka consumer lag (`lagThreshold: "10"`).
- **Kafka consumer lag:** `LOG-END-OFFSET - CURRENT-OFFSET` across partitions of `notification.events`. Rising lag means events are produced faster than workers consume them.
- **Backpressure:** Controlled slowing or buffering when downstream consumers cannot keep up — in EventFlow, Redis rate limiting (`429 Retry-After`), the PostgreSQL transactional outbox, and Kafka partitions absorb bursts without dropping notifications.
- **Failure recovery:** Pod restarts, temporary worker unavailability, Kafka consumer group rebalances, duplicate event replay deduplication (`NotificationDelivery.event_id` unique constraint), and PostgreSQL-scheduled retries.

## Test levels (configurable scenarios, not guarantees)

| Level | Users | Spawn rate | Duration | Notes |
|---|---|---|---|---|
| `smoke` | `5–10` (default `10`) | `2/s` | `30s` | Baseline sanity check & idempotency verification |
| `moderate` | `25–50` (default `30`) | `5/s` | `60s` | Sustained concurrency; exercises cache, DB, HPA |
| `stress` | `100` | `10/s` | `60s` | Guarded by `ALLOW_STRESS_TEST=true`; stop if cluster degrades |

## Running load tests

All scripts manage a temporary `kubectl port-forward` automatically when `EVENTFLOW_HOST` is unset.

```bash
# 1. Baseline snapshot
./load-tests/scripts/collect_metrics.sh

# 2. Smoke test (10 users, 30s, JWT auth, all scenarios)
./load-tests/scripts/run_load_test.sh smoke

# 3. Moderate load test (30 users, 60s)
./load-tests/scripts/run_load_test.sh moderate

# 4. API read benchmark comparing JWT vs API-key (PBKDF2) auth overhead
LOADTEST_TAGS=api LOADTEST_AUTH_MODE=jwt ./load-tests/scripts/run_load_test.sh smoke
LOADTEST_TAGS=api LOADTEST_AUTH_MODE=apikey ./load-tests/scripts/run_load_test.sh smoke

# 5. Sustained health CPU load for HPA verification
LOADTEST_TAGS=health LOADTEST_USERS=30 LOADTEST_DURATION=90s ./load-tests/scripts/run_load_test.sh moderate

# 6. Stress test (only if host RAM/CPU headroom permits)
ALLOW_STRESS_TEST=true ./load-tests/scripts/run_load_test.sh stress

# 7. Interactive Locust Web UI (manual port-forward first)
./scripts/kubernetes/port-forward.sh 18080
EVENTFLOW_LOADTEST_TENANTS_FILE=load-tests/results/test-tenants.json \
  load-tests/.venv/bin/locust -f load-tests/locustfile.py --host http://127.0.0.1:18080
```

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `EVENTFLOW_HOST` | auto port-forward | Override target URL (e.g., `http://127.0.0.1:8080`) |
| `LOADTEST_TARGET_SVC` | `frontend` | Port-forward `frontend` (via Nginx) or `backend` directly |
| `LOADTEST_AUTH_MODE` | `jwt` | `jwt` (fast HMAC) or `apikey` (exercises PBKDF2 hashing) |
| `LOADTEST_TAGS` | all | Space-separated tags: `health`, `api`, `notifications`, `idempotency`, `status` |
| `LOADTEST_ALLOW_429` | `true` | Treat expected `429 Too Many Requests` rate limits as handled |
| `LOADTEST_USERS` | preset | Override virtual user count |
| `LOADTEST_SPAWN_RATE` | preset | Override ramp-up rate (users/sec) |
| `LOADTEST_DURATION` | preset | Override duration (e.g., `30s`, `2m`) |

## Monitoring during tests

```bash
# Watch HPA, KEDA, and pod CPU/RAM live
watch -n 5 'kubectl --context kind-eventflow get hpa,scaledobject,pods -n eventflow && kubectl --context kind-eventflow top pods -n eventflow'

# Open existing Grafana dashboards (EventFlow Overview, Kafka Workers, Notification Processing, Postgres/Redis, Kubernetes Infra)
./scripts/monitoring/port-forward.sh grafana
```

## Controlled failure recovery tests

```bash
./load-tests/scripts/test_failure_recovery.sh all
# Or individually:
./load-tests/scripts/test_failure_recovery.sh api
./load-tests/scripts/test_failure_recovery.sh worker
./load-tests/scripts/test_failure_recovery.sh outage
./load-tests/scripts/test_failure_recovery.sh duplicate
```

None of these commands delete PVCs, database rows, Kafka topics, or the Kind cluster.

## Credentials & Git safety

- `provision_test_data.py` writes synthetic test credentials to `load-tests/results/test-tenants.json` with `chmod 0600`.
- `load-tests/results/*` (except `.gitkeep`) and `load-tests/.venv/` are ignored in Git.
- Never point this suite at production or send real recipient email addresses.
