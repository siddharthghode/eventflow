"""Lightweight OpenTelemetry tracing setup and W3C context propagation."""

import logging
import os
import threading

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SimpleSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

logger = logging.getLogger(__name__)

_propagator = TraceContextTextMapPropagator()
_init_lock = threading.Lock()
_initialized = False


def init_tracing(service_name: str | None = None):
    """Initialize the global TracerProvider once.

    Supported OTEL_TRACES_EXPORTER values:
    - "none" (default): lightweight in-process spans for W3C context propagation, zero export overhead.
    - "console": writes span JSON to stdout for local debugging.
    - "otlp": lazily uses opentelemetry-exporter-otlp-proto-http when OTEL_EXPORTER_OTLP_ENDPOINT is set.
    """
    global _initialized
    with _init_lock:
        if _initialized:
            return trace.get_tracer_provider()

        resolved_service = service_name or os.getenv("OTEL_SERVICE_NAME", "eventflow-backend")
        exporter_mode = os.getenv("OTEL_TRACES_EXPORTER", "none").strip().lower()
        resource = Resource.create(
            {
                "service.name": resolved_service,
                "service.namespace": "eventflow",
                "deployment.environment": os.getenv("EVENTFLOW_ENV", "local"),
            }
        )
        provider = TracerProvider(resource=resource)

        if exporter_mode == "console":
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        elif exporter_mode == "otlp":
            endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
            if endpoint:
                try:
                    from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                        OTLPSpanExporter,
                    )

                    provider.add_span_processor(
                        BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint))
                    )
                except ImportError:
                    logger.warning(
                        "OTEL_TRACES_EXPORTER=otlp requested but opentelemetry-exporter-otlp-proto-http "
                        "is not installed; continuing with in-process propagation only."
                    )
            else:
                logger.warning(
                    "OTEL_TRACES_EXPORTER=otlp requested without OTEL_EXPORTER_OTLP_ENDPOINT; "
                    "continuing with in-process propagation only."
                )

        trace.set_tracer_provider(provider)
        _initialized = True
        return provider


def get_tracer(name: str = "eventflow"):
    if not _initialized:
        init_tracing()
    return trace.get_tracer(name)


def get_current_trace_ids() -> tuple[str, str]:
    span = trace.get_current_span()
    ctx = span.get_span_context() if span is not None else None
    if ctx is None or not ctx.is_valid:
        return "", ""
    return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")


def inject_trace_headers(headers: dict | None = None) -> dict[str, str]:
    carrier: dict[str, str] = dict(headers) if headers else {}
    _propagator.inject(carrier)
    return carrier


def get_current_traceparent() -> str:
    return inject_trace_headers().get("traceparent", "")


def extract_trace_context(headers: dict | None) -> Context:
    if not headers:
        return Context()
    return _propagator.extract(headers)


def context_from_traceparent(traceparent: str | None) -> Context:
    if not traceparent:
        return Context()
    return _propagator.extract({"traceparent": traceparent})


def extract_kafka_trace_headers(record_headers) -> dict[str, str]:
    extracted: dict[str, str] = {}
    if not isinstance(record_headers, (list, tuple)):
        return extracted
    for key, value in record_headers:
        if value is None:
            continue
        decoded_key = key.decode("utf-8", errors="ignore") if isinstance(key, bytes) else str(key)
        decoded_val = value.decode("utf-8", errors="ignore") if isinstance(value, bytes) else str(value)
        if decoded_key.lower() in ("traceparent", "tracestate", "x-correlation-id"):
            extracted[decoded_key.lower()] = decoded_val
    return extracted


def to_kafka_headers(headers: dict[str, str] | None) -> list[tuple[str, bytes]]:
    if not headers:
        return []
    return [(str(k), str(v).encode("utf-8")) for k, v in headers.items() if v]
