"""Prometheus metrics for EventFlow API, outbox relay, Kafka, and workers.

Cardinality rule:
NEVER pass tenant IDs, email addresses, recipients, notification IDs, event IDs,
API keys, usernames, or raw URLs containing UUIDs as metric labels.
"""

import hmac
import logging
import os
import threading
import time

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.http import require_GET
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    multiprocess,
    start_http_server,
)

logger = logging.getLogger(__name__)


def ensure_prometheus_multiproc_dir() -> str:
    """Ensure PROMETHEUS_MULTIPROC_DIR exists before metric files are initialized."""
    multiproc_dir = os.getenv("PROMETHEUS_MULTIPROC_DIR", "").strip()
    if multiproc_dir:
        os.makedirs(multiproc_dir, exist_ok=True)
    return multiproc_dir


# Ensure the multiprocess directory exists before module-level metrics initialize mmap files
# (e.g., when a Kubernetes emptyDir is mounted at /tmp and shadows the image directory).
ensure_prometheus_multiproc_dir()

# HTTP request metrics (Gunicorn multiprocess-safe)
HTTP_REQUESTS_TOTAL = Counter(
    "eventflow_http_requests_total",
    "Total HTTP requests handled by the EventFlow Django API.",
    ("method", "view", "status"),
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "eventflow_http_request_duration_seconds",
    "HTTP request duration in seconds for the EventFlow Django API.",
    ("method", "view"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)
HTTP_ERRORS_TOTAL = Counter(
    "eventflow_http_errors_total",
    "Total HTTP 4xx and 5xx error responses returned by the EventFlow Django API.",
    ("method", "view", "status"),
)
HTTP_REQUESTS_IN_PROGRESS = Gauge(
    "eventflow_http_requests_in_progress",
    "Number of HTTP requests currently being handled.",
    ("method",),
    multiprocess_mode="livesum",
)

# Database operation metrics
DB_QUERY_DURATION_SECONDS = Histogram(
    "eventflow_db_query_duration_seconds",
    "PostgreSQL query execution latency in seconds.",
    ("operation",),
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
)
DB_QUERIES_TOTAL = Counter(
    "eventflow_db_queries_total",
    "Total database queries executed by Django.",
    ("operation", "status"),
)

# Notification creation metrics
NOTIFICATIONS_CREATED_TOTAL = Counter(
    "eventflow_notifications_created_total",
    "Total notification creation outcomes on POST /api/notifications/.",
    ("outcome",),
)

# Outbox relay and Kafka publish metrics
OUTBOX_PUBLISH_TOTAL = Counter(
    "eventflow_outbox_publish_total",
    "Total outbox relay publish attempts by outcome.",
    ("topic", "outcome"),
)
OUTBOX_RECOVERED_TOTAL = Counter(
    "eventflow_outbox_recovered_total",
    "Total stale outbox event claims recovered.",
)
KAFKA_PUBLISH_FAILURES_TOTAL = Counter(
    "eventflow_kafka_publish_failures_total",
    "Total Kafka publish failures encountered by the outbox relay.",
    ("topic",),
)
OUTBOX_EVENTS_GAUGE = Gauge(
    "eventflow_outbox_events",
    "Current number of outbox events in PostgreSQL by status.",
    ("status",),
    multiprocess_mode="livemax",
)
OUTBOX_OLDEST_PENDING_AGE_SECONDS = Gauge(
    "eventflow_outbox_oldest_pending_age_seconds",
    "Age in seconds of the oldest pending outbox event.",
    multiprocess_mode="livemax",
)
NOTIFICATION_STATUS_GAUGE = Gauge(
    "eventflow_notification_status_count",
    "Current number of notifications in PostgreSQL by status.",
    ("status",),
    multiprocess_mode="livemax",
)

# Worker metrics
WORKER_PROCESSED_TOTAL = Counter(
    "eventflow_worker_processed_total",
    "Total Kafka events or retry jobs processed by notification workers.",
    ("provider", "outcome", "mode"),
)
WORKER_PROCESSING_DURATION_SECONDS = Histogram(
    "eventflow_worker_processing_duration_seconds",
    "Time spent processing a single notification event in seconds.",
    ("provider", "mode"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)
WORKER_DELIVERY_TOTAL = Counter(
    "eventflow_worker_delivery_total",
    "Total notification delivery attempts by provider and outcome.",
    ("provider", "outcome"),
)
WORKER_RETRIES_TOTAL = Counter(
    "eventflow_worker_retries_total",
    "Total notification retry attempts scheduled.",
    ("provider",),
)
WORKER_INVALID_EVENTS_TOTAL = Counter(
    "eventflow_worker_invalid_events_total",
    "Total invalid or unsupported Kafka events committed and recorded as failed.",
)
WORKER_RECOVERED_TOTAL = Counter(
    "eventflow_worker_recovered_total",
    "Total stale notification delivery claims recovered.",
)

_metrics_server_lock = threading.Lock()
_metrics_server_started = False


def classify_sql_operation(sql: str | None) -> str:
    if not sql:
        return "OTHER"
    token = sql.lstrip().split(None, 1)[0].upper() if sql.lstrip() else ""
    if token in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        return token
    return "OTHER"


def render_prometheus_metrics() -> bytes:
    """Render metrics safely across both single-process and Gunicorn multi-process modes."""
    multiproc_dir = ensure_prometheus_multiproc_dir()
    if multiproc_dir and os.path.isdir(multiproc_dir):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        return generate_latest(registry)
    return generate_latest(REGISTRY)


def start_metrics_http_server(port: int, addr: str = "0.0.0.0") -> bool:
    """Start a lightweight background HTTP /metrics server for worker/relay processes."""
    global _metrics_server_started
    if port <= 0:
        return False
    with _metrics_server_lock:
        if _metrics_server_started:
            return False
        start_http_server(port, addr=addr)
        _metrics_server_started = True
        logger.info("Prometheus metrics HTTP server started", extra={"metrics_port": port})
        return True


def update_backlog_gauges():
    """Refresh outbox and notification status gauges with two small aggregate queries."""
    from django.db.models import Count, Min, Q
    from django.utils import timezone

    from notifications.models import Notification, OutboxEvent

    now = timezone.now()
    outbox_counts = OutboxEvent.objects.aggregate(
        pending=Count("id", filter=Q(status=OutboxEvent.Status.PENDING)),
        processing=Count("id", filter=Q(status=OutboxEvent.Status.PROCESSING)),
        published=Count("id", filter=Q(status=OutboxEvent.Status.PUBLISHED)),
        failed=Count("id", filter=Q(status=OutboxEvent.Status.FAILED)),
        oldest_pending=Min("created_at", filter=Q(status=OutboxEvent.Status.PENDING)),
    )
    for status_name in ("pending", "processing", "published", "failed"):
        OUTBOX_EVENTS_GAUGE.labels(status=status_name).set(outbox_counts[status_name] or 0)

    oldest_pending = outbox_counts["oldest_pending"]
    if oldest_pending is not None:
        age = max((now - oldest_pending).total_seconds(), 0.0)
    else:
        age = 0.0
    OUTBOX_OLDEST_PENDING_AGE_SECONDS.set(age)

    notif_counts = Notification.objects.aggregate(
        pending=Count("id", filter=Q(status=Notification.Status.PENDING)),
        processing=Count("id", filter=Q(status=Notification.Status.PROCESSING)),
        delivered=Count("id", filter=Q(status=Notification.Status.DELIVERED)),
        failed=Count("id", filter=Q(status=Notification.Status.FAILED)),
    )
    for status_name in ("pending", "processing", "delivered", "failed"):
        NOTIFICATION_STATUS_GAUGE.labels(status=status_name).set(notif_counts[status_name] or 0)


def _is_authorized_for_metrics(request) -> bool:
    configured_token = getattr(settings, "METRICS_AUTH_TOKEN", "").strip()
    auth_header = request.headers.get("Authorization", "")
    if configured_token:
        expected = f"Bearer {configured_token}"
        return hmac.compare_digest(auth_header, expected)
    # Without an explicit bearer token, only permit direct internal requests
    # (reject traffic arriving via reverse proxies such as Nginx/Ingress).
    if request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get("HTTP_X_REAL_IP"):
        return False
    return True


@require_GET
def metrics_view(request):
    """Internal Prometheus scrape endpoint for the Django API."""
    if not getattr(settings, "METRICS_ENABLED", True):
        return HttpResponse(status=404)
    if not _is_authorized_for_metrics(request):
        return HttpResponse("Forbidden", status=403, content_type="text/plain")
    payload = render_prometheus_metrics()
    return HttpResponse(payload, content_type=CONTENT_TYPE_LATEST)


class BacklogRefresher:
    """Rate-limit backlog gauge SQL queries inside polling loops."""

    def __init__(self, interval_seconds: float = 15.0):
        self.interval_seconds = max(interval_seconds, 1.0)
        self._last_refresh = 0.0

    def maybe_refresh(self):
        now = time.monotonic()
        if (now - self._last_refresh) < self.interval_seconds:
            return
        try:
            update_backlog_gauges()
            self._last_refresh = now
        except Exception:
            logger.exception("Failed to refresh outbox/notification Prometheus gauges")
