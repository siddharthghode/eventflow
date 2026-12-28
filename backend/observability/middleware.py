"""Django middleware for correlation IDs, HTTP/DB Prometheus metrics, and tracing."""

import logging
import re
import time
import uuid

from django.db import connection
from opentelemetry import trace
from opentelemetry.trace import SpanKind, StatusCode

from observability.context import bind_observability_context
from observability.metrics import (
    DB_QUERIES_TOTAL,
    DB_QUERY_DURATION_SECONDS,
    HTTP_ERRORS_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_IN_PROGRESS,
    HTTP_REQUESTS_TOTAL,
    classify_sql_operation,
)
from observability.tracing import extract_trace_context, get_tracer

logger = logging.getLogger("eventflow.http")

_SAFE_CORRELATION_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_QUIET_PATHS = frozenset({"/api/health/", "/metrics"})


def _resolve_correlation_id(request) -> str:
    candidate = (
        request.headers.get("X-Correlation-ID")
        or request.headers.get("X-Request-ID")
        or ""
    ).strip()
    if _SAFE_CORRELATION_RE.match(candidate):
        return candidate
    return str(uuid.uuid4())


def _resolve_view_label(request) -> str:
    match = getattr(request, "resolver_match", None)
    if match is None:
        return "unmatched"
    return match.view_name or match.route or "unknown"


def _db_timing_wrapper(execute, sql, params, many, context):
    operation = classify_sql_operation(sql)
    start = time.perf_counter()
    try:
        result = execute(sql, params, many, context)
    except Exception:
        duration = time.perf_counter() - start
        DB_QUERY_DURATION_SECONDS.labels(operation=operation).observe(duration)
        DB_QUERIES_TOTAL.labels(operation=operation, status="error").inc()
        raise
    duration = time.perf_counter() - start
    DB_QUERY_DURATION_SECONDS.labels(operation=operation).observe(duration)
    DB_QUERIES_TOTAL.labels(operation=operation, status="ok").inc()
    return result


class ObservabilityMiddleware:
    """Attach correlation ID, OpenTelemetry span, HTTP/DB metrics, and JSON access logs."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        correlation_id = _resolve_correlation_id(request)
        method = (request.method or "GET").upper()
        tracer = get_tracer("eventflow.http")
        parent_ctx = extract_trace_context(dict(request.headers))

        start = time.perf_counter()
        HTTP_REQUESTS_IN_PROGRESS.labels(method=method).inc()
        status_code = 500
        response = None
        try:
            with (
                bind_observability_context(correlation_id=correlation_id),
                tracer.start_as_current_span(
                    f"HTTP {method}",
                    context=parent_ctx,
                    kind=SpanKind.SERVER,
                ) as span,
                connection.execute_wrapper(_db_timing_wrapper),
            ):
                request.correlation_id = correlation_id
                response = self.get_response(request)
                status_code = response.status_code
                view_label = _resolve_view_label(request)
                span.update_name(f"HTTP {method} {view_label}")
                span.set_attribute("http.request.method", method)
                span.set_attribute("http.route", view_label)
                span.set_attribute("http.response.status_code", status_code)
                span.set_attribute("eventflow.correlation_id", correlation_id)
                if status_code >= 500:
                    span.set_status(StatusCode.ERROR)
                response["X-Correlation-ID"] = correlation_id
                return response
        except Exception:
            current_span = trace.get_current_span()
            if current_span is not None:
                current_span.set_status(StatusCode.ERROR)
            raise
        finally:
            duration = time.perf_counter() - start
            HTTP_REQUESTS_IN_PROGRESS.labels(method=method).dec()
            view_label = _resolve_view_label(request)
            status_label = str(status_code)
            HTTP_REQUESTS_TOTAL.labels(method=method, view=view_label, status=status_label).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(method=method, view=view_label).observe(duration)
            if status_code >= 400:
                HTTP_ERRORS_TOTAL.labels(method=method, view=view_label, status=status_label).inc()

            if request.path not in _QUIET_PATHS or status_code >= 400:
                logger.info(
                    "HTTP request completed",
                    extra={
                        "correlation_id": correlation_id,
                        "method": method,
                        "view": view_label,
                        "status_code": status_code,
                        "duration_ms": round(duration * 1000, 2),
                    },
                )
