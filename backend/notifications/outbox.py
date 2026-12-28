from datetime import timedelta
import logging
import os
import random
import re
import socket
import uuid

from django.conf import settings
from django.db import DatabaseError, transaction
from django.utils import timezone

from kafka.errors import KafkaError

from messaging.kafka_client import KafkaPublishError, create_producer, publish_notification_event
from messaging.kafka_events import EventValidationError
from notifications.models import OutboxEvent
from observability.context import bind_observability_context
from observability.metrics import (
    KAFKA_PUBLISH_FAILURES_TOTAL,
    OUTBOX_PUBLISH_TOTAL,
    OUTBOX_RECOVERED_TOTAL,
)
from observability.tracing import (
    context_from_traceparent,
    get_tracer,
    inject_trace_headers,
    to_kafka_headers,
)

logger = logging.getLogger(__name__)

_SECRET_PATTERNS = (
    (re.compile(r"\bef_[A-Za-z0-9_]+\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)(password|secret|token|api[_-]?key)\s*([:=])\s*\S+"), r"\1\2[REDACTED]"),
)
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]+")


def default_worker_id():
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def sanitize_error_message(error, *, max_length=500):
    """Return a bounded, single-line, redacted error summary safe to persist."""
    if isinstance(error, Exception):
        raw = f"{error.__class__.__name__}: {error}"
    else:
        raw = str(error)
    cleaned = _CONTROL_CHARS.sub(" ", raw).strip()
    for pattern, replacement in _SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    if len(cleaned) > max_length:
        return cleaned[: max_length - 3] + "..."
    return cleaned


def calculate_retry_delay_seconds(
    attempts,
    *,
    base_seconds=None,
    max_seconds=None,
    jitter_seconds=None,
):
    base = settings.OUTBOX_BACKOFF_BASE_SECONDS if base_seconds is None else base_seconds
    cap = settings.OUTBOX_BACKOFF_MAX_SECONDS if max_seconds is None else max_seconds
    jitter_cap = settings.OUTBOX_BACKOFF_JITTER_SECONDS if jitter_seconds is None else jitter_seconds

    exponent = max(attempts - 1, 0)
    exponential = min(base * (2 ** exponent), cap)
    jitter = random.uniform(0.0, max(jitter_cap, 0.0)) if jitter_cap > 0 else 0.0
    return exponential + jitter


def recover_stale_processing_events(
    *,
    now=None,
    lock_timeout_seconds=None,
    max_attempts=None,
    backoff_base_seconds=None,
    backoff_max_seconds=None,
    backoff_jitter_seconds=None,
):
    """Release events left in processing longer than lock_timeout_seconds."""
    current_time = now or timezone.now()
    timeout = settings.OUTBOX_LOCK_TIMEOUT_SECONDS if lock_timeout_seconds is None else lock_timeout_seconds
    limit = settings.OUTBOX_MAX_ATTEMPTS if max_attempts is None else max_attempts
    cutoff = current_time - timedelta(seconds=timeout)

    with transaction.atomic():
        stale_events = list(
            OutboxEvent.objects.select_for_update(skip_locked=True)
            .filter(status=OutboxEvent.Status.PROCESSING, locked_at__lte=cutoff)
            .order_by("locked_at", "created_at")
        )
        if not stale_events:
            return 0

        for event in stale_events:
            event.locked_at = None
            event.locked_by = ""
            event.updated_at = current_time
            if event.attempts >= limit:
                event.status = OutboxEvent.Status.FAILED
                event.last_error = "Stale processing claim exceeded maximum attempts."
            else:
                delay = calculate_retry_delay_seconds(
                    event.attempts,
                    base_seconds=backoff_base_seconds,
                    max_seconds=backoff_max_seconds,
                    jitter_seconds=backoff_jitter_seconds,
                )
                event.status = OutboxEvent.Status.PENDING
                event.available_at = current_time + timedelta(seconds=delay)
                event.last_error = "Recovered stale processing claim after lock timeout."

        OutboxEvent.objects.bulk_update(
            stale_events,
            ("status", "available_at", "locked_at", "locked_by", "last_error", "updated_at"),
        )

    OUTBOX_RECOVERED_TOTAL.inc(len(stale_events))
    logger.warning(
        "Recovered stale outbox events",
        extra={"recovered_count": len(stale_events), "lock_timeout_seconds": timeout},
    )
    return len(stale_events)


def claim_pending_events(*, batch_size=None, worker_id=None, now=None):
    """Atomically claim due pending events using FOR UPDATE SKIP LOCKED.

    Commits immediately before any Kafka network call so database locks are
    never held while waiting for broker acknowledgements.
    """
    current_time = now or timezone.now()
    size = settings.OUTBOX_BATCH_SIZE if batch_size is None else batch_size
    owner = worker_id or default_worker_id()

    with transaction.atomic():
        events = list(
            OutboxEvent.objects.select_for_update(skip_locked=True)
            .filter(status=OutboxEvent.Status.PENDING, available_at__lte=current_time)
            .order_by("available_at", "created_at")[:size]
        )
        if not events:
            return []

        for event in events:
            event.status = OutboxEvent.Status.PROCESSING
            event.attempts += 1
            event.locked_at = current_time
            event.locked_by = owner
            event.updated_at = current_time

        OutboxEvent.objects.bulk_update(
            events,
            ("status", "attempts", "locked_at", "locked_by", "updated_at"),
        )
    return events


def mark_event_published(event, *, worker_id, now=None):
    current_time = now or timezone.now()
    updated = OutboxEvent.objects.filter(
        pk=event.pk,
        status=OutboxEvent.Status.PROCESSING,
        locked_by=worker_id,
    ).update(
        status=OutboxEvent.Status.PUBLISHED,
        published_at=current_time,
        locked_at=None,
        locked_by="",
        last_error="",
        updated_at=current_time,
    )
    if updated == 0:
        logger.warning(
            "Outbox event ownership changed before publish acknowledgement was recorded; "
            "duplicate publish is possible (at-least-once delivery)",
            extra={"outbox_event_id": str(event.pk), "worker_id": worker_id},
        )
        return False
    return True


def mark_event_retry_or_failed(
    event,
    error,
    *,
    worker_id,
    now=None,
    max_attempts=None,
    permanent=False,
    backoff_base_seconds=None,
    backoff_max_seconds=None,
    backoff_jitter_seconds=None,
):
    current_time = now or timezone.now()
    limit = settings.OUTBOX_MAX_ATTEMPTS if max_attempts is None else max_attempts
    sanitized_error = sanitize_error_message(error)
    exhausted = permanent or event.attempts >= limit

    update_fields = {
        "locked_at": None,
        "locked_by": "",
        "last_error": sanitized_error,
        "updated_at": current_time,
    }
    if exhausted:
        update_fields["status"] = OutboxEvent.Status.FAILED
        outcome = OutboxEvent.Status.FAILED
    else:
        delay = calculate_retry_delay_seconds(
            event.attempts,
            base_seconds=backoff_base_seconds,
            max_seconds=backoff_max_seconds,
            jitter_seconds=backoff_jitter_seconds,
        )
        update_fields["status"] = OutboxEvent.Status.PENDING
        update_fields["available_at"] = current_time + timedelta(seconds=delay)
        outcome = OutboxEvent.Status.PENDING

    updated = OutboxEvent.objects.filter(
        pk=event.pk,
        status=OutboxEvent.Status.PROCESSING,
        locked_by=worker_id,
    ).update(**update_fields)
    if updated == 0:
        logger.warning(
            "Outbox event ownership changed before failure state was recorded",
            extra={"outbox_event_id": str(event.pk), "worker_id": worker_id},
        )
        return None
    return outcome


def relay_outbox_batch(
    *,
    batch_size=None,
    worker_id=None,
    max_attempts=None,
    lock_timeout_seconds=None,
    backoff_base_seconds=None,
    backoff_max_seconds=None,
    backoff_jitter_seconds=None,
    producer=None,
    publisher=None,
    now=None,
):
    """Recover stale claims, claim one pending batch, and publish to Kafka."""
    current_time = now or timezone.now()
    owner = worker_id or default_worker_id()
    limit = settings.OUTBOX_MAX_ATTEMPTS if max_attempts is None else max_attempts
    active_publisher = publish_notification_event if publisher is None else publisher

    stats = {
        "recovered": recover_stale_processing_events(
            now=current_time,
            lock_timeout_seconds=lock_timeout_seconds,
            max_attempts=limit,
            backoff_base_seconds=backoff_base_seconds,
            backoff_max_seconds=backoff_max_seconds,
            backoff_jitter_seconds=backoff_jitter_seconds,
        ),
        "claimed": 0,
        "published": 0,
        "retried": 0,
        "failed": 0,
    }

    claimed = claim_pending_events(batch_size=batch_size, worker_id=owner, now=current_time)
    stats["claimed"] = len(claimed)
    if not claimed:
        return stats

    owned_producer = producer is None
    active_producer = producer
    try:
        if active_producer is None and active_publisher is publish_notification_event:
            try:
                active_producer = create_producer()
            except (KafkaError, OSError, TimeoutError) as error:
                for event in claimed:
                    outcome = mark_event_retry_or_failed(
                        event,
                        error,
                        worker_id=owner,
                        now=timezone.now() if now is None else current_time,
                        max_attempts=limit,
                        backoff_base_seconds=backoff_base_seconds,
                        backoff_max_seconds=backoff_max_seconds,
                        backoff_jitter_seconds=backoff_jitter_seconds,
                    )
                    if outcome == OutboxEvent.Status.FAILED:
                        stats["failed"] += 1
                        OUTBOX_PUBLISH_TOTAL.labels(topic=event.topic, outcome="producer_init_error").inc()
                    elif outcome == OutboxEvent.Status.PENDING:
                        stats["retried"] += 1
                        OUTBOX_PUBLISH_TOTAL.labels(topic=event.topic, outcome="producer_init_error").inc()
                    KAFKA_PUBLISH_FAILURES_TOTAL.labels(topic=event.topic).inc()
                logger.warning(
                    "Kafka producer initialization failed; released claimed outbox batch",
                    extra={"claimed_count": len(claimed)},
                )
                return stats

        tracer = get_tracer("eventflow.outbox")
        for event in claimed:
            parent_ctx = context_from_traceparent(getattr(event, "traceparent", ""))
            with (
                bind_observability_context(
                    event_id=str(event.pk),
                    notification_id=str(event.aggregate_id),
                ),
                tracer.start_as_current_span("outbox.relay_publish", context=parent_ctx) as span,
            ):
                span.set_attribute("messaging.system", "kafka")
                span.set_attribute("messaging.destination.name", event.topic)
                span.set_attribute("eventflow.event_id", str(event.pk))
                span.set_attribute("eventflow.notification_id", str(event.aggregate_id))
                try:
                    if active_publisher is publish_notification_event:
                        kafka_headers = to_kafka_headers(inject_trace_headers())
                        active_publisher(
                            event.payload,
                            topic=event.topic,
                            producer=active_producer,
                            headers=kafka_headers,
                        )
                    else:
                        active_publisher(event.payload, topic=event.topic, producer=active_producer)
                except EventValidationError as error:
                    outcome = mark_event_retry_or_failed(
                        event,
                        error,
                        worker_id=owner,
                        now=timezone.now() if now is None else current_time,
                        max_attempts=limit,
                        permanent=True,
                        backoff_base_seconds=backoff_base_seconds,
                        backoff_max_seconds=backoff_max_seconds,
                        backoff_jitter_seconds=backoff_jitter_seconds,
                    )
                    if outcome == OutboxEvent.Status.FAILED:
                        stats["failed"] += 1
                    OUTBOX_PUBLISH_TOTAL.labels(topic=event.topic, outcome="validation_error").inc()
                    logger.error(
                        "Outbox event payload failed validation; marked failed permanently",
                        extra={
                            "outbox_event_id": str(event.pk),
                            "tenant_id": str(event.tenant_id),
                            "aggregate_id": str(event.aggregate_id),
                            "attempts": event.attempts,
                        },
                    )
                    continue
                except (KafkaPublishError, OSError, TimeoutError, ValueError) as error:
                    outcome = mark_event_retry_or_failed(
                        event,
                        error,
                        worker_id=owner,
                        now=timezone.now() if now is None else current_time,
                        max_attempts=limit,
                        backoff_base_seconds=backoff_base_seconds,
                        backoff_max_seconds=backoff_max_seconds,
                        backoff_jitter_seconds=backoff_jitter_seconds,
                    )
                    if outcome == OutboxEvent.Status.FAILED:
                        stats["failed"] += 1
                        OUTBOX_PUBLISH_TOTAL.labels(topic=event.topic, outcome="failed").inc()
                    elif outcome == OutboxEvent.Status.PENDING:
                        stats["retried"] += 1
                        OUTBOX_PUBLISH_TOTAL.labels(topic=event.topic, outcome="retried").inc()
                    KAFKA_PUBLISH_FAILURES_TOTAL.labels(topic=event.topic).inc()
                    logger.warning(
                        "Outbox event publish failed",
                        extra={
                            "outbox_event_id": str(event.pk),
                            "tenant_id": str(event.tenant_id),
                            "aggregate_id": str(event.aggregate_id),
                            "attempts": event.attempts,
                            "outcome": outcome,
                        },
                    )
                    continue

                try:
                    recorded = mark_event_published(
                        event,
                        worker_id=owner,
                        now=timezone.now() if now is None else current_time,
                    )
                except DatabaseError:
                    logger.exception(
                        "Kafka acknowledged outbox event but DB status update failed; "
                        "event will be republished after lock recovery (at-least-once delivery)",
                        extra={
                            "outbox_event_id": str(event.pk),
                            "tenant_id": str(event.tenant_id),
                            "aggregate_id": str(event.aggregate_id),
                        },
                    )
                    raise

                if recorded:
                    stats["published"] += 1
                    OUTBOX_PUBLISH_TOTAL.labels(topic=event.topic, outcome="published").inc()
    finally:
        if owned_producer and active_producer is not None:
            try:
                active_producer.close(timeout=settings.KAFKA_DELIVERY_TIMEOUT_SECONDS)
            except Exception:
                logger.exception("Outbox relay producer shutdown failed")

    return stats


def requeue_failed_events(*, event_id=None, limit=100, now=None):
    """Manually reset failed outbox event(s) back to pending with a fresh retry budget.

    Preserves event IDs and payloads so downstream consumers can deduplicate.
    """
    current_time = now or timezone.now()
    with transaction.atomic():
        queryset = OutboxEvent.objects.select_for_update().filter(status=OutboxEvent.Status.FAILED)
        if event_id is not None:
            queryset = queryset.filter(pk=event_id)
        events = list(queryset.order_by("created_at")[:limit])
        if not events:
            return 0
        for event in events:
            event.status = OutboxEvent.Status.PENDING
            event.attempts = 0
            event.available_at = current_time
            event.locked_at = None
            event.locked_by = ""
            event.last_error = ""
            event.updated_at = current_time
        OutboxEvent.objects.bulk_update(
            events,
            ("status", "attempts", "available_at", "locked_at", "locked_by", "last_error", "updated_at"),
        )
    return len(events)
