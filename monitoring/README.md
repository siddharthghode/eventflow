# EventFlow Observability & Monitoring (Phase 12)

Lightweight, production-oriented observability stack for the local Kind cluster (`namespace: monitoring`), kept cleanly separate from the EventFlow application Helm release. All day-to-day commands are also recorded in [docs/commands.md](../docs/commands.md).

## 1. Core concepts explained simply

| Concept / Tool | What it is | What question it answers in EventFlow |
|---|---|---|
| **Metrics** | Numeric time-series measurements (counters, gauges, histograms) scraped periodically. Cheap to store and alert on. | *How many requests/sec? What is p95 latency? What is Kafka consumer lag?* |
| **Logs** | Timestamped, structured JSON event records emitted by applications and containers. | *Why did notification `X` fail? Which correlation/event ID triggered this error?* |
| **Traces** | Linked spans representing a single request/event moving across services (`API → DB → Outbox → Kafka → Worker → Email`). | *Where was the 800ms spent? Did the failure happen in PostgreSQL, Kafka, or SES?* |
| **Alerts** | Rules evaluated continuously on metrics that fire when a condition persists (`for:`). | *Is the API 5xx rate above 5%? Is a PVC over 85% full?* |
| **Prometheus** | Time-series database and scraper that pulls `/metrics` from EventFlow, exporters, and Kubernetes, and evaluates alert rules. | Stores and queries metrics using **PromQL**. |
| **Grafana** | Visualization UI combining Prometheus metrics and Loki logs in provisioned dashboards. | Gives operators one dashboard for health, latency, lag, and pods. |
| **Loki** | Log aggregation database indexed by low-cardinality labels (`namespace`, `app`, `level`, `service`) instead of full-text indexes. | Stores structured JSON logs cheaply (`SingleBinary` + filesystem locally). |
| **Grafana Alloy** | Lightweight OpenTelemetry/Loki telemetry collector DaemonSet that tails `/var/log/pods` and ships logs to Loki. | Replaces deprecated Promtail with minimal RAM usage. |
| **Alertmanager** | Receives firing alerts from Prometheus, groups/deduplicates them, silences maintenance windows, and routes notifications. | Uses a `local-null` receiver locally (no email/Slack/paid integrations required). |

## 2. Directory layout

```text
monitoring/
├── kustomization.yaml                       # Generates dashboard ConfigMaps + applies rules/monitors
├── alerts/
│   └── eventflow-alerts.yaml                # PrometheusRule (9 EventFlow infra & app alerts)
├── servicemonitors/
│   └── eventflow-servicemonitors.yaml       # Scrapes backend:8000, outbox-relay:9101, notification-worker:9102
├── dashboards/
│   ├── eventflow-overview.json              # API RPS, error rate, avg/p95 latency, create outcomes
│   ├── notification-processing.json         # Outbox backlog/age, delivery outcomes, notification status
│   ├── kafka-workers.json                   # Kafka consumer lag per partition, worker rate/latency, KEDA replicas
│   ├── kubernetes-infra.json                # Node/Pod CPU & RAM, restarts, Deployment/HPA/KEDA replicas, PVC %
│   └── postgres-redis.json                  # Postgres/Redis pod stats, DB query rate/p95 latency, PVC %, network I/O
└── README.md
```

GitOps manifests live separately under `gitops/`:

- [gitops/applications/monitoring.yaml](../gitops/applications/monitoring.yaml) — 5 separate Argo CD `Application`s (`kube-prometheus-stack`, `loki`, `alloy`, `kafka-exporter`, `eventflow-monitoring-resources`).
- [gitops/environments/local/monitoring-values.yaml](../gitops/environments/local/monitoring-values.yaml) — `kube-prometheus-stack` `96.11.1` values.
- [gitops/environments/local/loki-values.yaml](../gitops/environments/local/loki-values.yaml) — `grafana/loki` `7.8.0` `SingleBinary` values.
- [gitops/environments/local/alloy-values.yaml](../gitops/environments/local/alloy-values.yaml) — `grafana/alloy` `1.17.0` DaemonSet log collector values.
- [gitops/environments/local/kafka-exporter-values.yaml](../gitops/environments/local/kafka-exporter-values.yaml) — `prometheus-kafka-exporter` `4.2.0` values.

## 3. Application instrumentation & cardinality safety

EventFlow exposes internal Prometheus endpoints using `prometheus-client`:

| Service | Endpoint | Notes |
|---|---|---|
| Django API (`backend`) | `http://backend:8000/metrics` | Uses `PROMETHEUS_MULTIPROC_DIR` + `config/gunicorn.conf.py` (`child_exit`) for accurate aggregation across Gunicorn's 2 workers. Rejected behind reverse proxies (`X-Forwarded-For`) unless `METRICS_AUTH_TOKEN` Bearer auth is set; Nginx returns `404` on `/metrics`. |
| Outbox relay (`outbox-relay`) | `http://outbox-relay:9101/metrics` | Dedicated internal HTTP server (`OUTBOX_RELAY_METRICS_PORT=9101`). Refreshes PostgreSQL backlog gauges every `15s`. |
| Notification worker (`notification-worker`) | `http://notification-worker:9102/metrics` | Dedicated internal HTTP server (`NOTIFICATION_WORKER_METRICS_PORT=9102`). |
| Kafka lag exporter (`kafka-exporter`) | `http://kafka-exporter:9308/metrics` | Reuses a single tiny Go exporter because KEDA runs with `--enable-prometheus-metrics=false` and `apache/kafka:4.4.0` has no native Prometheus endpoint. |

**Strict low-cardinality label policy:** EventFlow metrics never include `tenant_id`, `email`, `recipient`, `notification_id`, `event_id`, `api_key`, `username`, or raw URL paths with UUIDs. Only bounded labels (`method`, `view`, `status`, `operation`, `outcome`, `provider`, `mode`, `topic`) are used.

**Dead-letter note:** EventFlow does not yet have a Kafka dead-letter topic (exhausted/invalid events are recorded durably in PostgreSQL with `status=failed`). We track `eventflow_worker_invalid_events_total`, `eventflow_outbox_events{status="failed"}`, and `eventflow_notification_status_count{status="failed"}`.

## 4. Structured JSON logging & security

All EventFlow Python services emit single-line JSON (`LOG_FORMAT=json`) via `observability.logging.StructuredJsonFormatter`, including `timestamp`, `level`, `logger`, `service`, `message`, `correlation_id`, `event_id`, `notification_id`, `trace_id`, and `span_id`.

Automatic redaction masks:
- API keys matching `ef_...`
- `Bearer <token>` values
- `password`, `secret`, `token`, `api_key`, and `authorization` fields/patterns
- Extra fields named `recipient`, `email`, `subject`, `message`, `cookie`, `credentials`

Grafana Alloy tails `/var/log/pods` and ships logs for **all** namespaces (Django API, outbox relay, notification workers, Kafka, PostgreSQL, Redis, Kubernetes system containers) to Loki, promoting only `level` and `service` as labels and keeping `correlation_id`, `event_id`, and `trace_id` as Loki structured metadata.

## 5. Distributed tracing (OpenTelemetry) & Tempo architecture

EventFlow instruments the full flow using lightweight `opentelemetry-api` + `opentelemetry-sdk` (zero heavy auto-instrumentation agents):

```text
API HTTP request (ObservabilityMiddleware: extracts/creates W3C traceparent)
  → PostgreSQL transaction (services.create_notification_with_outbox stores traceparent)
  → Outbox relay (outbox.relay_outbox_batch links child span & injects Kafka headers)
  → Kafka (record headers: traceparent, tracestate, x-correlation-id; v1 JSON schema unchanged)
  → Notification worker (worker.process_kafka_record extracts headers & creates consumer span)
  → Email delivery (worker._deliver_claimed creates email.deliver span)
```

**Why Grafana Tempo is NOT deployed on local Kind:** Running Tempo + an OpenTelemetry Collector typically requires an extra `~400–700MiB` RAM and additional persistent storage on top of an already populated desktop host (~15GiB total RAM, ~6GiB available before monitoring). Therefore, locally EventFlow defaults to `OTEL_TRACES_EXPORTER=none` (zero network/RAM overhead while still propagating real `trace_id` and `span_id` into JSON logs!) or `OTEL_TRACES_EXPORTER=console` for local span debugging.

**To enable Tempo in production (or a larger cluster):**
1. Install `grafana/tempo` (`SingleBinary` or distributed mode) and `opentelemetry-collector` in `monitoring`.
2. Install `opentelemetry-exporter-otlp-proto-http` in the backend image.
3. Set `OTEL_TRACES_EXPORTER=otlp` and `OTEL_EXPORTER_OTLP_ENDPOINT=http://tempo.monitoring.svc.cluster.local:4318/v1/traces`.
4. Add a Tempo datasource to Grafana (`uid: tempo`) with `tracesToLogsV2` linked to Loki via `trace_id`.

Delivery guarantees and manual Kafka offset commit behavior are completely unaffected by tracing.

## 6. Useful PromQL queries

### HTTP request rate (requests/sec)
```promql
sum by (method, view) (rate(eventflow_http_requests_total[5m]))
```

### HTTP 5xx error rate (%)
```promql
100 * (
  sum(rate(eventflow_http_errors_total{status=~"5.."}[5m]))
  /
  clamp_min(sum(rate(eventflow_http_requests_total[5m])), 0.001)
)
```

### p95 HTTP request latency (seconds)
```promql
histogram_quantile(0.95, sum by (le) (rate(eventflow_http_request_duration_seconds_bucket[5m])))
```

### Pod CPU usage (cores)
```promql
sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="eventflow", container!="", container!="POD"}[5m]))
```

### Pod memory usage (working set bytes)
```promql
sum by (pod) (container_memory_working_set_bytes{namespace="eventflow", container!="", container!="POD"})
```

### Kafka consumer lag (total and per partition)
```promql
sum by (topic, partition) (kafka_consumergroup_lag{consumergroup="eventflow-notification-workers"})
```

### Notification delivery failure rate (%)
```promql
100 * (
  sum(rate(eventflow_worker_delivery_total{outcome="failed"}[5m]))
  /
  clamp_min(sum(rate(eventflow_worker_delivery_total[5m])), 0.001)
)
```

### Transactional outbox backlog & oldest pending event age
```promql
max(eventflow_outbox_events{status="pending"})
max(eventflow_outbox_oldest_pending_age_seconds)
```

### Useful LogQL queries (Grafana → Explore → Loki)
```logql
{namespace="eventflow", service="eventflow-backend"} | json
{namespace="eventflow", level="ERROR"} | json
{namespace="eventflow"} | json | correlation_id="<uuid>"
{namespace="eventflow"} | json | event_id="<uuid>"
```

## 7. Alert rules & thresholds

All alerts live in [alerts/eventflow-alerts.yaml](alerts/eventflow-alerts.yaml) and route to Alertmanager's `local-null` receiver (visible in Alertmanager UI without email/Slack/paid integrations).

| Alert | Expression / Threshold | For | Severity | Purpose |
|---|---|---|---|---|
| `EventFlowHighCPUUsage` | Pod CPU > 85% of CPU limit | `5m` | warning | Detect CPU throttling / need to scale |
| `EventFlowHighMemoryUsage` | Pod working-set RAM > 85% of limit | `5m` | warning | Catch memory pressure before OOMKill |
| `EventFlowPodCrashLooping` | Restarts >= 3 in `15m` | `2m` | critical | Detect failing startups or crash loops |
| `EventFlowPersistentVolumeHighUsage` | PVC used > 85% of capacity | `5m` | critical | Prevent PostgreSQL/Kafka disk exhaustion |
| `EventFlowHighAPIErrorRate` | HTTP 5xx > 5% of total requests | `3m` | critical | Flag API or dependency outages |
| `EventFlowHighRequestLatency` | p95 HTTP latency > `1.0s` | `5m` | warning | Surface slow queries or saturation |
| `EventFlowKafkaConsumerLagHigh` | Consumer group lag > `50` | `5m` | warning | Detect stuck or under-scaled workers |
| `EventFlowOutboxBacklogGrowing` | Pending > `25` or oldest age > `120s` | `3m` | warning | Catch stalled outbox relay or Kafka outage |
| `EventFlowNotificationDeliveryFailures` | >= `3` failed deliveries in `10m` | `2m` | critical | Flag SES/provider rejections or bad payloads |

## 8. Resource budget (local Kind)

| Component | CPU Req / Limit | RAM Req / Limit | Storage | Retention |
|---|---|---|---|---|
| `prometheus-operator` | `50m` / `200m` | `64Mi` / `192Mi` | — | — |
| `prometheus` | `100m` / `500m` | `256Mi` / `768Mi` | `2Gi` PVC | `2d` / `1GB` |
| `grafana` + sidecar | `65m` / `400m` | `176Mi` / `384Mi` | ephemeral | — |
| `alertmanager` | `25m` / `100m` | `32Mi` / `96Mi` | ephemeral | `24h` |
| `kube-state-metrics` | `25m` / `100m` | `48Mi` / `128Mi` | — | — |
| `node-exporter` | `20m` / `100m` | `24Mi` / `64Mi` | — | — |
| `loki` (`SingleBinary`) | `50m` / `300m` | `128Mi` / `384Mi` | `2Gi` PVC | `24h` |
| `alloy` (`DaemonSet`) | `50m` / `200m` | `64Mi` / `192Mi` | host `/var/log` (ro) | — |
| `kafka-exporter` | `10m` / `100m` | `24Mi` / `64Mi` | — | — |

> **Local Kind note:** `local-path-provisioner` (hostPath-backed volumes) does not expose block-level `kubelet_volume_stats_used_bytes` metrics, so `EventFlowPersistentVolumeHighUsage` and the PVC gauge panel remain empty locally and activate automatically on CSI-backed volumes (e.g., AWS EBS in Phase 13–14).

Control-plane scrapers (`kubeControllerManager`, `kubeScheduler`, `kubeEtcd`, `kubeProxy`) and Loki distributed microservices/caches/MinIO/canary are disabled locally. All Services remain `ClusterIP` only.

## 9. Lifecycle & access commands

```bash
# Install or upgrade the monitoring stack on Kind
./scripts/monitoring/install.sh

# Check pods, services, PVCs, ServiceMonitors, PrometheusRules, dashboards, and resource usage
./scripts/monitoring/status.sh

# Access UIs locally (never exposed publicly)
./scripts/monitoring/port-forward.sh grafana        # http://127.0.0.1:3000
./scripts/monitoring/port-forward.sh prometheus     # http://127.0.0.1:9090
./scripts/monitoring/port-forward.sh alertmanager   # http://127.0.0.1:9093
./scripts/monitoring/port-forward.sh loki           # http://127.0.0.1:3100

# Retrieve the locally generated Grafana admin password
kubectl --context kind-eventflow -n monitoring get secret grafana-admin-credentials \
  -o jsonpath='{.data.admin-password}' | base64 -d; echo

# Uninstall monitoring safely (retains PVCs and leaves EventFlow untouched)
./scripts/monitoring/uninstall.sh

# GitOps activation (after pushing Phase 12 to origin/main)
kubectl --context kind-eventflow apply -f gitops/applications/monitoring.yaml
```
