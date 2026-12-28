from datetime import timedelta
import json
import logging
import time
import uuid

from django.conf import settings
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone
from kafka.errors import CommitFailedError, KafkaError
from kafka.structs import OffsetAndMetadata, TopicPartition
from opentelemetry.trace import SpanKind, StatusCode

from messaging.kafka_client import create_consumer
from messaging.kafka_events import EventValidationError, deserialize_notification_event
from notifications.email_providers import (
    EmailDeliveryResult,
    PermanentEmailDeliveryError,
    TransientEmailDeliveryError,
    get_email_provider,
)
from notifications.models import Notification, NotificationDelivery
from notifications.outbox import (
    calculate_retry_delay_seconds,
    default_worker_id,
    sanitize_error_message,
)
from observability.context import bind_observability_context
from observability.metrics import (
    WORKER_DELIVERY_TOTAL,
    WORKER_INVALID_EVENTS_TOTAL,
    WORKER_PROCESSED_TOTAL,
    WORKER_PROCESSING_DURATION_SECONDS,
    WORKER_RECOVERED_TOTAL,
    WORKER_RETRIES_TOTAL,
)
from observability.tracing import (
    extract_kafka_trace_headers,
    extract_trace_context,
    get_tracer,
)

logger = logging.getLogger(__name__)


def _parse_optional_uuid(raw_value):
    try:
        return uuid.UUID(str(raw_value))
    except (ValueError, TypeError, AttributeError):
        return None


def _extract_invalid_event_metadata(raw_value):
    if isinstance(raw_value, bytes):
        try:
            raw_value = raw_value.decode("utf-8")
        except UnicodeDecodeError:
            return None, uuid.UUID(int=0), uuid.UUID(int=0)
    if not isinstance(raw_value, str):
        return None, uuid.UUID(int=0), uuid.UUID(int=0)
    try:
        data = json.loads(raw_value)
    except json.JSONDecodeError:
        return None, uuid.UUID(int=0), uuid.UUID(int=0)
    if not isinstance(data, dict):
        return None, uuid.UUID(int=0), uuid.UUID(int=0)
    return (
        _parse_optional_uuid(data.get("event_id")),
        _parse_optional_uuid(data.get("notification_id")) or uuid.UUID(int=0),
        _parse_optional_uuid(data.get("tenant_id")) or uuid.UUID(int=0),
    )


def _record_invalid_event(raw_value, error, *, provider_name):
    event_id, notification_uuid, tenant_uuid = _extract_invalid_event_metadata(raw_value)
    if event_id is None:
        return None
    sanitized = sanitize_error_message(error)
    delivery, _ = NotificationDelivery.objects.get_or_create(
        event_id=event_id,
        defaults={
            "notification_uuid": notification_uuid,
            "tenant_uuid": tenant_uuid,
            "provider": provider_name,
            "status": NotificationDelivery.Status.FAILED,
            "attempts": 0,
            "last_error": sanitized,
        },
    )
    return delivery


def claim_delivery_for_event(
    event,
    *,
    worker_id,
    provider_name,
    now=None,
    max_attempts=None,
    lock_timeout_seconds=None,
):
    """Durably claim a Kafka notification event for delivery.

    Uses PostgreSQL unique(event_id) + SELECT ... FOR UPDATE so concurrent
    workers cannot normally process the same event simultaneously. Commits
    before returning so no DB lock is held during email provider I/O.

    Returns (delivery, notification_or_none, action) where action is one of:
    - "claimed"
    - "duplicate_delivered"
    - "duplicate_failed"
    - "already_scheduled"
    - "in_progress"
    - "not_found"
    - "tenant_mismatch"
    - "exhausted"
    """
    current_time = now or timezone.now()
    limit = settings.NOTIFICATION_MAX_ATTEMPTS if max_attempts is None else max_attempts
    timeout = (
        settings.NOTIFICATION_DELIVERY_LOCK_TIMEOUT_SECONDS
        if lock_timeout_seconds is None
        else lock_timeout_seconds
    )
    cutoff = current_time - timedelta(seconds=timeout)
    event_uuid = uuid.UUID(event["event_id"])
    notification_uuid = uuid.UUID(event["notification_id"])
    tenant_uuid = uuid.UUID(event["tenant_id"])

    with transaction.atomic():
        try:
            with transaction.atomic():
                delivery = NotificationDelivery.objects.select_for_update().get(event_id=event_uuid)
            created = False
        except NotificationDelivery.DoesNotExist:
            try:
                with transaction.atomic():
                    delivery = NotificationDelivery.objects.create(
                        event_id=event_uuid,
                        notification_uuid=notification_uuid,
                        tenant_uuid=tenant_uuid,
                        provider=provider_name,
                        status=NotificationDelivery.Status.PROCESSING,
                        attempts=1,
                        locked_at=current_time,
                        locked_by=worker_id,
                    )
                created = True
            except IntegrityError:
                delivery = NotificationDelivery.objects.select_for_update().get(event_id=event_uuid)
                created = False

        if not created:
            if delivery.status == NotificationDelivery.Status.DELIVERED:
                return delivery, None, "duplicate_delivered"
            if delivery.status == NotificationDelivery.Status.FAILED:
                return delivery, None, "duplicate_failed"
            if delivery.status == NotificationDelivery.Status.PENDING:
                return delivery, None, "already_scheduled"

            # Status is PROCESSING: only take over if the previous claim is stale.
            if delivery.locked_at is not None and delivery.locked_at > cutoff:
                return delivery, None, "in_progress"

            if delivery.attempts >= limit:
                delivery.status = NotificationDelivery.Status.FAILED
                delivery.locked_at = None
                delivery.locked_by = ""
                delivery.next_retry_at = None
                delivery.last_error = "Stale delivery claim exceeded maximum attempts."
                delivery.updated_at = current_time
                delivery.save(
                    update_fields=(
                        "status",
                        "locked_at",
                        "locked_by",
                        "next_retry_at",
                        "last_error",
                        "updated_at",
                    )
                )
                if delivery.notification_id is not None:
                    notification = Notification.objects.filter(pk=delivery.notification_id).first()
                    if notification is not None and notification.status != Notification.Status.DELIVERED:
                        notification.status = Notification.Status.FAILED
                        notification.save(update_fields=("status", "updated_at"))
                return delivery, None, "exhausted"

            notification = Notification.objects.filter(pk=notification_uuid).first()
            if notification is None:
                delivery.status = NotificationDelivery.Status.FAILED
                delivery.locked_at = None
                delivery.locked_by = ""
                delivery.last_error = "Notification not found."
                delivery.save(update_fields=("status", "locked_at", "locked_by", "last_error", "updated_at"))
                return delivery, None, "not_found"
            if notification.tenant_id != tenant_uuid:
                delivery.status = NotificationDelivery.Status.FAILED
                delivery.locked_at = None
                delivery.locked_by = ""
                delivery.last_error = "Tenant mismatch between event and notification."
                delivery.save(update_fields=("status", "locked_at", "locked_by", "last_error", "updated_at"))
                return delivery, None, "tenant_mismatch"
            if notification.status == Notification.Status.DELIVERED:
                delivery.notification = notification
                delivery.tenant_id = notification.tenant_id
                delivery.status = NotificationDelivery.Status.DELIVERED
                delivery.locked_at = None
                delivery.locked_by = ""
                delivery.delivered_at = delivery.delivered_at or current_time
                delivery.last_error = "Notification already delivered by another event."
                delivery.save(
                    update_fields=(
                        "notification",
                        "tenant",
                        "status",
                        "locked_at",
                        "locked_by",
                        "delivered_at",
                        "last_error",
                        "updated_at",
                    )
                )
                return delivery, None, "duplicate_delivered"

            delivery.notification = notification
            delivery.tenant_id = notification.tenant_id
            delivery.provider = provider_name
            delivery.attempts += 1
            delivery.locked_at = current_time
            delivery.locked_by = worker_id
            delivery.save(
                update_fields=(
                    "notification",
                    "tenant",
                    "provider",
                    "attempts",
                    "locked_at",
                    "locked_by",
                    "updated_at",
                )
            )
            notification.status = Notification.Status.PROCESSING
            notification.save(update_fields=("status", "updated_at"))
            return delivery, notification, "claimed"

        # Newly created delivery row: validate notification existence & tenant match.
        notification = Notification.objects.filter(pk=notification_uuid).first()
        if notification is None:
            delivery.status = NotificationDelivery.Status.FAILED
            delivery.locked_at = None
            delivery.locked_by = ""
            delivery.last_error = "Notification not found."
            delivery.save(update_fields=("status", "locked_at", "locked_by", "last_error", "updated_at"))
            return delivery, None, "not_found"

        if notification.tenant_id != tenant_uuid:
            delivery.status = NotificationDelivery.Status.FAILED
            delivery.locked_at = None
            delivery.locked_by = ""
            delivery.last_error = "Tenant mismatch between event and notification."
            delivery.save(update_fields=("status", "locked_at", "locked_by", "last_error", "updated_at"))
            return delivery, None, "tenant_mismatch"

        if notification.status == Notification.Status.DELIVERED:
            delivery.notification = notification
            delivery.tenant_id = notification.tenant_id
            delivery.status = NotificationDelivery.Status.DELIVERED
            delivery.locked_at = None
            delivery.locked_by = ""
            delivery.delivered_at = current_time
            delivery.last_error = "Notification already delivered by another event."
            delivery.save(
                update_fields=(
                    "notification",
                    "tenant",
                    "status",
                    "locked_at",
                    "locked_by",
                    "delivered_at",
                    "last_error",
                    "updated_at",
                )
            )
            return delivery, None, "duplicate_delivered"

        delivery.notification = notification
        delivery.tenant_id = notification.tenant_id
        delivery.save(update_fields=("notification", "tenant", "updated_at"))
        notification.status = Notification.Status.PROCESSING
        notification.save(update_fields=("status", "updated_at"))
        return delivery, notification, "claimed"


def _mark_delivery_succeeded(delivery, notification, result, *, worker_id, now):
    with transaction.atomic():
        updated = NotificationDelivery.objects.filter(
            pk=delivery.pk,
            status=NotificationDelivery.Status.PROCESSING,
            locked_by=worker_id,
        ).update(
            provider=result.provider,
            provider_message_id=result.message_id,
            status=NotificationDelivery.Status.DELIVERED,
            delivered_at=now,
            next_retry_at=None,
            locked_at=None,
            locked_by="",
            last_error="",
            updated_at=now,
        )
        if updated == 0:
            logger.warning(
                "Delivery ownership changed before success was recorded; "
                "external email may have been sent more than once (at-least-once delivery)",
                extra={
                    "event_id": str(delivery.event_id),
                    "notification_id": str(delivery.notification_uuid),
                    "worker_id": worker_id,
                },
            )
            return False
        notification_row = Notification.objects.select_for_update().filter(pk=notification.pk).first()
        if notification_row is not None and notification_row.status != Notification.Status.DELIVERED:
            notification_row.status = Notification.Status.DELIVERED
            notification_row.save(update_fields=("status", "updated_at"))
    return True


def _mark_delivery_failed_or_retry(
    delivery,
    notification,
    error,
    *,
    worker_id,
    now,
    max_attempts,
    permanent=False,
    retry_base_seconds=None,
    retry_max_seconds=None,
    retry_jitter_seconds=None,
):
    sanitized = sanitize_error_message(error)
    exhausted = permanent or delivery.attempts >= max_attempts
    base = settings.NOTIFICATION_RETRY_BASE_SECONDS if retry_base_seconds is None else retry_base_seconds
    cap = settings.NOTIFICATION_RETRY_MAX_SECONDS if retry_max_seconds is None else retry_max_seconds
    jitter = settings.NOTIFICATION_RETRY_JITTER_SECONDS if retry_jitter_seconds is None else retry_jitter_seconds

    with transaction.atomic():
        fields = {
            "locked_at": None,
            "locked_by": "",
            "last_error": sanitized,
            "updated_at": now,
        }
        if exhausted:
            fields["status"] = NotificationDelivery.Status.FAILED
            fields["next_retry_at"] = None
            outcome = NotificationDelivery.Status.FAILED
        else:
            delay = calculate_retry_delay_seconds(
                delivery.attempts,
                base_seconds=base,
                max_seconds=cap,
                jitter_seconds=jitter,
            )
            fields["status"] = NotificationDelivery.Status.PENDING
            fields["next_retry_at"] = now + timedelta(seconds=delay)
            outcome = NotificationDelivery.Status.PENDING

        updated = NotificationDelivery.objects.filter(
            pk=delivery.pk,
            status=NotificationDelivery.Status.PROCESSING,
            locked_by=worker_id,
        ).update(**fields)
        if updated == 0:
            logger.warning(
                "Delivery ownership changed before failure state was recorded",
                extra={"event_id": str(delivery.event_id), "worker_id": worker_id},
            )
            return None

        if notification is not None:
            notification_row = Notification.objects.select_for_update().filter(pk=notification.pk).first()
            if notification_row is not None and notification_row.status != Notification.Status.DELIVERED:
                target_status = (
                    Notification.Status.FAILED if exhausted else Notification.Status.PROCESSING
                )
                if notification_row.status != target_status:
                    notification_row.status = target_status
                    notification_row.save(update_fields=("status", "updated_at"))
    return outcome


def _deliver_claimed(
    delivery,
    notification,
    *,
    provider,
    worker_id,
    now=None,
    max_attempts=None,
    retry_base_seconds=None,
    retry_max_seconds=None,
    retry_jitter_seconds=None,
):
    limit = settings.NOTIFICATION_MAX_ATTEMPTS if max_attempts is None else max_attempts
    tracer = get_tracer("eventflow.email")
    with tracer.start_as_current_span("email.deliver") as span:
        span.set_attribute("eventflow.provider", provider.name)
        span.set_attribute("eventflow.event_id", str(delivery.event_id))
        span.set_attribute("eventflow.notification_id", str(delivery.notification_uuid))
        span.set_attribute("eventflow.attempt", delivery.attempts)
        try:
            result = provider.send(notification)
        except PermanentEmailDeliveryError as error:
            span.set_status(StatusCode.ERROR)
            outcome = _mark_delivery_failed_or_retry(
                delivery,
                notification,
                error,
                worker_id=worker_id,
                now=now or timezone.now(),
                max_attempts=limit,
                permanent=True,
                retry_base_seconds=retry_base_seconds,
                retry_max_seconds=retry_max_seconds,
                retry_jitter_seconds=retry_jitter_seconds,
            )
            WORKER_DELIVERY_TOTAL.labels(provider=provider.name, outcome="failed").inc()
            logger.error(
                "Permanent notification delivery failure",
                extra={
                    "event_id": str(delivery.event_id),
                    "notification_id": str(delivery.notification_uuid),
                    "tenant_id": str(delivery.tenant_uuid),
                    "attempts": delivery.attempts,
                    "outcome": outcome,
                },
            )
            return outcome or "ownership_lost"
        except (TransientEmailDeliveryError, OSError, TimeoutError, RuntimeError) as error:
            span.set_status(StatusCode.ERROR)
            outcome = _mark_delivery_failed_or_retry(
                delivery,
                notification,
                error,
                worker_id=worker_id,
                now=now or timezone.now(),
                max_attempts=limit,
                permanent=False,
                retry_base_seconds=retry_base_seconds,
                retry_max_seconds=retry_max_seconds,
                retry_jitter_seconds=retry_jitter_seconds,
            )
            if outcome == NotificationDelivery.Status.PENDING:
                WORKER_RETRIES_TOTAL.labels(provider=provider.name).inc()
                WORKER_DELIVERY_TOTAL.labels(provider=provider.name, outcome="retried").inc()
            else:
                WORKER_DELIVERY_TOTAL.labels(provider=provider.name, outcome="failed").inc()
            logger.warning(
                "Transient notification delivery failure",
                extra={
                    "event_id": str(delivery.event_id),
                    "notification_id": str(delivery.notification_uuid),
                    "tenant_id": str(delivery.tenant_uuid),
                    "attempts": delivery.attempts,
                    "outcome": outcome,
                },
            )
            return "retried" if outcome == NotificationDelivery.Status.PENDING else (outcome or "ownership_lost")

        try:
            recorded = _mark_delivery_succeeded(
                delivery,
                notification,
                result,
                worker_id=worker_id,
                now=now or timezone.now(),
            )
        except DatabaseError:
            span.set_status(StatusCode.ERROR)
            logger.exception(
                "Email provider accepted notification but DB status update failed; "
                "duplicate email delivery is possible after recovery (at-least-once delivery)",
                extra={
                    "event_id": str(delivery.event_id),
                    "notification_id": str(delivery.notification_uuid),
                    "provider_message_id": result.message_id,
                },
            )
            raise
        if recorded:
            WORKER_DELIVERY_TOTAL.labels(provider=provider.name, outcome="delivered").inc()
        return "delivered" if recorded else "ownership_lost"


def process_notification_event(
    event,
    *,
    worker_id=None,
    provider=None,
    now=None,
    max_attempts=None,
    lock_timeout_seconds=None,
    retry_base_seconds=None,
    retry_max_seconds=None,
    retry_jitter_seconds=None,
):
    """Process one validated notification event.

    Returns (outcome, should_commit_offset).
    """
    owner = worker_id or default_worker_id()
    active_provider = get_email_provider() if provider is None else provider
    delivery, notification, action = claim_delivery_for_event(
        event,
        worker_id=owner,
        provider_name=active_provider.name,
        now=now,
        max_attempts=max_attempts,
        lock_timeout_seconds=lock_timeout_seconds,
    )

    if action == "in_progress":
        return action, False
    if action != "claimed":
        # Duplicate, already scheduled in PostgreSQL, or permanently rejected.
        return action, True

    outcome = _deliver_claimed(
        delivery,
        notification,
        provider=active_provider,
        worker_id=owner,
        now=now,
        max_attempts=max_attempts,
        retry_base_seconds=retry_base_seconds,
        retry_max_seconds=retry_max_seconds,
        retry_jitter_seconds=retry_jitter_seconds,
    )
    return outcome, True


def _commit_record_offset(consumer, record):
    try:
        consumer.commit(
            offsets={
                TopicPartition(record.topic, record.partition): OffsetAndMetadata(
                    record.offset + 1, ""
                )
            }
        )
    except CommitFailedError:
        logger.warning(
            "Kafka offset commit failed during rebalance; record will be deduplicated on replay",
            extra={
                "kafka_topic": record.topic,
                "kafka_partition": record.partition,
                "kafka_offset": record.offset,
            },
        )


def process_kafka_record(
    consumer,
    record,
    *,
    worker_id=None,
    provider=None,
    max_attempts=None,
    lock_timeout_seconds=None,
):
    """Validate, process, and manually commit a single Kafka record."""
    active_provider = get_email_provider() if provider is None else provider
    start = time.perf_counter()
    trace_headers = extract_kafka_trace_headers(getattr(record, "headers", None))
    parent_ctx = extract_trace_context(trace_headers)
    tracer = get_tracer("eventflow.worker")
    correlation_id = trace_headers.get("x-correlation-id", "")

    with (
        bind_observability_context(correlation_id=correlation_id or None),
        tracer.start_as_current_span(
            "kafka.consume_notification",
            context=parent_ctx,
            kind=SpanKind.CONSUMER,
        ) as span,
    ):
        span.set_attribute("messaging.system", "kafka")
        span.set_attribute("messaging.destination.name", record.topic)
        span.set_attribute("messaging.kafka.partition", record.partition)
        span.set_attribute("messaging.kafka.offset", record.offset)
        try:
            event = deserialize_notification_event(record.value)
        except EventValidationError as error:
            span.set_status(StatusCode.ERROR)
            WORKER_INVALID_EVENTS_TOTAL.inc()
            WORKER_PROCESSED_TOTAL.labels(
                provider=active_provider.name,
                outcome="invalid_event",
                mode="consume",
            ).inc()
            WORKER_PROCESSING_DURATION_SECONDS.labels(
                provider=active_provider.name,
                mode="consume",
            ).observe(time.perf_counter() - start)
            logger.error(
                "Invalid or unsupported Kafka notification event; recording failure and committing offset",
                extra={
                    "kafka_topic": record.topic,
                    "kafka_partition": record.partition,
                    "kafka_offset": record.offset,
                    "error": sanitize_error_message(error),
                },
            )
            _record_invalid_event(record.value, error, provider_name=active_provider.name)
            _commit_record_offset(consumer, record)
            return "invalid_event"

        span.set_attribute("eventflow.event_id", event["event_id"])
        span.set_attribute("eventflow.notification_id", event["notification_id"])
        with bind_observability_context(
            event_id=event["event_id"],
            notification_id=event["notification_id"],
        ):
            outcome, should_commit = process_notification_event(
                event,
                worker_id=worker_id,
                provider=active_provider,
                max_attempts=max_attempts,
                lock_timeout_seconds=lock_timeout_seconds,
            )
            if should_commit:
                _commit_record_offset(consumer, record)
            WORKER_PROCESSED_TOTAL.labels(
                provider=active_provider.name,
                outcome=str(outcome),
                mode="consume",
            ).inc()
            WORKER_PROCESSING_DURATION_SECONDS.labels(
                provider=active_provider.name,
                mode="consume",
            ).observe(time.perf_counter() - start)
            return outcome


def recover_stale_deliveries(
    *,
    now=None,
    lock_timeout_seconds=None,
    max_attempts=None,
    retry_base_seconds=None,
    retry_max_seconds=None,
    retry_jitter_seconds=None,
):
    current_time = now or timezone.now()
    timeout = (
        settings.NOTIFICATION_DELIVERY_LOCK_TIMEOUT_SECONDS
        if lock_timeout_seconds is None
        else lock_timeout_seconds
    )
    limit = settings.NOTIFICATION_MAX_ATTEMPTS if max_attempts is None else max_attempts
    base = settings.NOTIFICATION_RETRY_BASE_SECONDS if retry_base_seconds is None else retry_base_seconds
    cap = settings.NOTIFICATION_RETRY_MAX_SECONDS if retry_max_seconds is None else retry_max_seconds
    jitter = settings.NOTIFICATION_RETRY_JITTER_SECONDS if retry_jitter_seconds is None else retry_jitter_seconds
    cutoff = current_time - timedelta(seconds=timeout)

    with transaction.atomic():
        stale = list(
            NotificationDelivery.objects.select_for_update(skip_locked=True)
            .filter(status=NotificationDelivery.Status.PROCESSING, locked_at__lte=cutoff)
            .order_by("locked_at", "created_at")
        )
        if not stale:
            return 0

        for delivery in stale:
            delivery.locked_at = None
            delivery.locked_by = ""
            delivery.updated_at = current_time
            if delivery.attempts >= limit:
                delivery.status = NotificationDelivery.Status.FAILED
                delivery.next_retry_at = None
                delivery.last_error = "Stale delivery claim exceeded maximum attempts."
                if delivery.notification_id is not None:
                    notification = Notification.objects.filter(pk=delivery.notification_id).first()
                    if notification is not None and notification.status != Notification.Status.DELIVERED:
                        notification.status = Notification.Status.FAILED
                        notification.save(update_fields=("status", "updated_at"))
            else:
                delay = calculate_retry_delay_seconds(
                    delivery.attempts,
                    base_seconds=base,
                    max_seconds=cap,
                    jitter_seconds=jitter,
                )
                delivery.status = NotificationDelivery.Status.PENDING
                delivery.next_retry_at = current_time + timedelta(seconds=delay)
                delivery.last_error = "Recovered stale delivery claim after lock timeout."

        NotificationDelivery.objects.bulk_update(
            stale,
            ("status", "next_retry_at", "locked_at", "locked_by", "last_error", "updated_at"),
        )

    WORKER_RECOVERED_TOTAL.inc(len(stale))
    logger.warning("Recovered stale notification deliveries", extra={"recovered_count": len(stale)})
    return len(stale)


def claim_due_retries(*, batch_size=None, worker_id=None, now=None):
    current_time = now or timezone.now()
    size = settings.NOTIFICATION_RETRY_BATCH_SIZE if batch_size is None else batch_size
    owner = worker_id or default_worker_id()

    with transaction.atomic():
        deliveries = list(
            NotificationDelivery.objects.select_for_update(skip_locked=True)
            .filter(status=NotificationDelivery.Status.PENDING, next_retry_at__lte=current_time)
            .order_by("next_retry_at", "created_at")[:size]
        )
        if not deliveries:
            return []
        for delivery in deliveries:
            delivery.status = NotificationDelivery.Status.PROCESSING
            delivery.attempts += 1
            delivery.locked_at = current_time
            delivery.locked_by = owner
            delivery.updated_at = current_time
        NotificationDelivery.objects.bulk_update(
            deliveries,
            ("status", "attempts", "locked_at", "locked_by", "updated_at"),
        )
    return deliveries


def process_due_retries(
    *,
    worker_id=None,
    provider=None,
    batch_size=None,
    max_attempts=None,
    lock_timeout_seconds=None,
    retry_base_seconds=None,
    retry_max_seconds=None,
    retry_jitter_seconds=None,
    now=None,
):
    current_time = now or timezone.now()
    owner = worker_id or default_worker_id()
    active_provider = get_email_provider() if provider is None else provider
    limit = settings.NOTIFICATION_MAX_ATTEMPTS if max_attempts is None else max_attempts

    stats = {
        "recovered": recover_stale_deliveries(
            now=current_time,
            lock_timeout_seconds=lock_timeout_seconds,
            max_attempts=limit,
            retry_base_seconds=retry_base_seconds,
            retry_max_seconds=retry_max_seconds,
            retry_jitter_seconds=retry_jitter_seconds,
        ),
        "claimed": 0,
        "delivered": 0,
        "retried": 0,
        "failed": 0,
    }

    claimed = claim_due_retries(batch_size=batch_size, worker_id=owner, now=current_time)
    stats["claimed"] = len(claimed)
    for delivery in claimed:
        notification = Notification.objects.filter(pk=delivery.notification_uuid).first()
        if notification is None:
            _mark_delivery_failed_or_retry(
                delivery,
                None,
                PermanentEmailDeliveryError("Notification not found during retry."),
                worker_id=owner,
                now=current_time,
                max_attempts=limit,
                permanent=True,
            )
            stats["failed"] += 1
            continue
        if notification.tenant_id != delivery.tenant_uuid:
            _mark_delivery_failed_or_retry(
                delivery,
                None,
                PermanentEmailDeliveryError("Tenant mismatch during retry."),
                worker_id=owner,
                now=current_time,
                max_attempts=limit,
                permanent=True,
            )
            stats["failed"] += 1
            continue
        if notification.status == Notification.Status.DELIVERED:
            _mark_delivery_succeeded(
                delivery,
                notification,
                EmailDeliveryResult(
                    provider=delivery.provider,
                    message_id=delivery.provider_message_id,
                ),
                worker_id=owner,
                now=current_time,
            )
            stats["delivered"] += 1
            continue

        start_retry = time.perf_counter()
        with bind_observability_context(
            event_id=str(delivery.event_id),
            notification_id=str(delivery.notification_uuid),
        ):
            outcome = _deliver_claimed(
                delivery,
                notification,
                provider=active_provider,
                worker_id=owner,
                now=now,
                max_attempts=limit,
                retry_base_seconds=retry_base_seconds,
                retry_max_seconds=retry_max_seconds,
                retry_jitter_seconds=retry_jitter_seconds,
            )
        WORKER_PROCESSED_TOTAL.labels(
            provider=active_provider.name,
            outcome=str(outcome),
            mode="retry",
        ).inc()
        WORKER_PROCESSING_DURATION_SECONDS.labels(
            provider=active_provider.name,
            mode="retry",
        ).observe(time.perf_counter() - start_retry)
        if outcome == "delivered":
            stats["delivered"] += 1
        elif outcome == "retried":
            stats["retried"] += 1
        elif outcome == NotificationDelivery.Status.FAILED:
            stats["failed"] += 1
    return stats


def run_worker_loop(
    stop_event,
    *,
    mode="all",
    worker_id=None,
    provider=None,
    topic=None,
    group_id=None,
    max_attempts=None,
    lock_timeout_seconds=None,
    retry_batch_size=None,
    retry_poll_interval=None,
    on_event=None,
    on_retry_stats=None,
):
    owner = worker_id or default_worker_id()
    active_provider = get_email_provider() if provider is None else provider
    poll_interval = (
        settings.NOTIFICATION_RETRY_POLL_INTERVAL_SECONDS
        if retry_poll_interval is None
        else retry_poll_interval
    )

    if mode == "retry":
        while not stop_event.is_set():
            try:
                stats = process_due_retries(
                    worker_id=owner,
                    provider=active_provider,
                    batch_size=retry_batch_size,
                    max_attempts=max_attempts,
                    lock_timeout_seconds=lock_timeout_seconds,
                )
                if on_retry_stats and any(stats.values()):
                    on_retry_stats(stats)
            except DatabaseError as error:
                logger.exception("Retry poll batch failed due to database error: %s", error)
            stop_event.wait(poll_interval)
        return

    consumer = create_consumer(topic=topic, group_id=group_id)
    try:
        while not stop_event.is_set():
            if mode == "all":
                try:
                    stats = process_due_retries(
                        worker_id=owner,
                        provider=active_provider,
                        batch_size=retry_batch_size,
                        max_attempts=max_attempts,
                        lock_timeout_seconds=lock_timeout_seconds,
                    )
                    if on_retry_stats and any(stats.values()):
                        on_retry_stats(stats)
                except DatabaseError:
                    logger.exception("Retry poll failed during worker loop")

            records = consumer.poll(timeout_ms=settings.KAFKA_CONSUMER_POLL_TIMEOUT_MS)
            if not records:
                continue

            for partition_records in records.values():
                for record in partition_records:
                    if stop_event.is_set():
                        return
                    outcome = process_kafka_record(
                        consumer,
                        record,
                        worker_id=owner,
                        provider=active_provider,
                        max_attempts=max_attempts,
                        lock_timeout_seconds=lock_timeout_seconds,
                    )
                    if on_event:
                        on_event(record, outcome)
    except (KafkaError, OSError):
        logger.exception("Notification worker Kafka consumer failed")
        raise
    finally:
        consumer.close(autocommit=False)
