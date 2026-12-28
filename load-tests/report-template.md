# EventFlow Performance Benchmark Report

Copy this template for each benchmark run. **Never invent or estimate metrics** — record only values observed from real executions.

## Test metadata

- **Test date (UTC / local):** `<YYYY-MM-DD HH:MM TZ>`
- **Git commit:** `<git rev-parse --short HEAD>`
- **Deployed image tag:** `<EVENTFLOW_DEPLOYED_COMMIT>`
- **Target environment:** `kind-eventflow` (single control-plane node)
- **Email provider:** `console` (synthetic `@example.test` recipients only)

## Hardware and cluster configuration

- **Host CPU / RAM / disk:** `<nproc> cores / <free -h> / <df -h>`
- **Kind / Kubernetes version:** `<kind --version / kubectl version>`
- **Backend Gunicorn workers / limits:** `2 sync workers / cpu 100m..500m, mem 256Mi..512Mi`
- **Outbox relay limits:** `cpu 50m..300m, mem 128Mi..256Mi`
- **Notification worker limits:** `cpu 50m..300m, mem 128Mi..256Mi`
- **Kafka partitions / consumer group:** `3 / eventflow-notification-workers`
- **PostgreSQL / Redis limits:** `pg 100m..500m / 256Mi..512Mi`, `redis 50m..200m / 64Mi..128Mi`
- **HPA / KEDA config:** `backend CPU 1-3 @ 70%`, `notification-worker lag 1-3 @ 10`

## Workload configuration

- **Test level:** `smoke | moderate | stress`
- **Scenario / tags:** `<all | health | api | notifications | idempotency>`
- **Auth mode:** `<jwt | apikey>`
- **Simulated users / spawn rate:** `<users> / <rate/s>`
- **Test duration:** `<seconds>`
- **Isolated test tenants:** `<count>`
- **Rate limit (`NOTIFICATION_RATE_LIMIT`):** `<value>/60s per tenant`

## Results summary

| Metric | Observed value | Notes |
|---|---|---|
| Total requests | | |
| Requests per second (RPS) | | |
| Average response time (ms) | | |
| Median latency / p50 (ms) | | |
| p95 latency (ms) | | |
| p99 latency (ms) | | |
| Error rate (%) | | |
| Expected 429 rate-limited responses | | |
| Notification throughput (delivered/s) | | |
| Peak Kafka consumer lag | | |
| Peak outbox backlog (`pending`+`processing`) | | |
| Worker processing rate (msg/s) | | |
| Peak `backend` replicas (HPA) | | |
| Peak `notification-worker` replicas (KEDA) | | |

## Resource consumption (`kubectl top`)

| Component | Baseline CPU / RAM | Peak CPU / RAM | Post-test CPU / RAM |
|---|---|---|---|
| Node (`eventflow-control-plane`) | | | |
| `backend` (sum across replicas) | | | |
| `outbox-relay` | | | |
| `notification-worker` (sum across replicas) | | | |
| `postgres-0` | | | |
| `redis` | | | |
| `kafka-0` | | | |
| `frontend` | | | |

## Bottlenecks identified

- `<Describe measured bottleneck, query plan, or saturation point>`

## Optimizations evaluated (before vs. after)

| Optimization | Before (metric) | After (metric) | Decision |
|---|---|---|---|
| `<none yet / specific change>` | | | |

## Observed limitations

- `<Rate limits, partition count, single-node CPU contention, PBKDF2 API key cost, etc.>`
