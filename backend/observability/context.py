"""Thread- and async-safe context variables for correlation, event, and trace IDs."""

from contextlib import contextmanager
from contextvars import ContextVar

_correlation_id: ContextVar[str] = ContextVar("eventflow_correlation_id", default="")
_event_id: ContextVar[str] = ContextVar("eventflow_event_id", default="")
_notification_id: ContextVar[str] = ContextVar("eventflow_notification_id", default="")


def get_correlation_id() -> str:
    return _correlation_id.get()


def set_correlation_id(value: str):
    return _correlation_id.set(str(value) if value else "")


def get_event_id() -> str:
    return _event_id.get()


def get_notification_id() -> str:
    return _notification_id.get()


@contextmanager
def bind_observability_context(*, correlation_id=None, event_id=None, notification_id=None):
    tokens = []
    if correlation_id is not None:
        tokens.append((_correlation_id, _correlation_id.set(str(correlation_id))))
    if event_id is not None:
        tokens.append((_event_id, _event_id.set(str(event_id))))
    if notification_id is not None:
        tokens.append((_notification_id, _notification_id.set(str(notification_id))))
    try:
        yield
    finally:
        for var, token in reversed(tokens):
            var.reset(token)
