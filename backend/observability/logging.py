"""Structured JSON logging with automatic secret redaction and trace correlation."""

from datetime import datetime, timezone
import json
import logging
import os
import re

from observability.context import get_correlation_id, get_event_id, get_notification_id
from observability.tracing import get_current_trace_ids

_REDACT_PATTERNS = (
    (re.compile(r"\bef_[A-Za-z0-9_]+\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer [REDACTED]"),
    (
        re.compile(r"(?i)\b(password|secret|token|api[_-]?key|authorization)\s*([:=])\s*\S+"),
        r"\1\2[REDACTED]",
    ),
)

_SENSITIVE_EXTRA_KEYS = frozenset(
    {
        "password",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "x_api_key",
        "authorization",
        "cookie",
        "set_cookie",
        "credentials",
        "recipient",
        "email",
        "message",
        "subject",
    }
)

_RESERVED_RECORD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)


def redact_text(value: str) -> str:
    cleaned = str(value)
    for pattern, replacement in _REDACT_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def _safe_json_value(key: str, value):
    if key.lower() in _SENSITIVE_EXTRA_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_safe_json_value(key, item) for item in value[:20]]
    if isinstance(value, dict):
        return {str(k): _safe_json_value(str(k), v) for k, v in list(value.items())[:20]}
    return redact_text(str(value))


class StructuredJsonFormatter(logging.Formatter):
    """Render log records as single-line JSON suitable for Loki and Grafana Alloy."""

    def __init__(self, service_name: str | None = None):
        super().__init__()
        self.service_name = service_name or os.getenv("OTEL_SERVICE_NAME", "eventflow-backend")

    def format(self, record: logging.LogRecord) -> str:
        trace_id, span_id = get_current_trace_ids()
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "service": self.service_name,
            "message": redact_text(record.getMessage()),
        }

        correlation_id = getattr(record, "correlation_id", None) or get_correlation_id()
        event_id = getattr(record, "event_id", None) or get_event_id()
        notification_id = getattr(record, "notification_id", None) or get_notification_id()
        if correlation_id:
            payload["correlation_id"] = str(correlation_id)
        if event_id:
            payload["event_id"] = str(event_id)
        if notification_id:
            payload["notification_id"] = str(notification_id)
        if trace_id:
            payload["trace_id"] = trace_id
        if span_id:
            payload["span_id"] = span_id

        for key, value in record.__dict__.items():
            if key in _RESERVED_RECORD_ATTRS or key.startswith("_"):
                continue
            if key in ("correlation_id", "event_id", "notification_id"):
                continue
            payload[key] = _safe_json_value(key, value)

        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        if record.stack_info:
            payload["stack"] = redact_text(self.formatStack(record.stack_info))

        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
