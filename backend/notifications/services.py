import uuid

from django.conf import settings
from django.db import transaction

from messaging.kafka_events import create_notification_created_event
from notifications.models import Notification, OutboxEvent
from observability.tracing import get_current_traceparent, get_tracer


def build_notification_outbox_event(notification, *, traceparent=""):
    """Build an unsaved OutboxEvent using the shared Kafka v1 event schema."""
    event_id = uuid.uuid4()
    payload = create_notification_created_event(
        tenant_id=notification.tenant_id,
        notification_id=notification.pk,
        occurred_at=notification.created_at,
        event_id=event_id,
    )
    return OutboxEvent(
        id=event_id,
        tenant_id=notification.tenant_id,
        event_type=payload["event_type"],
        aggregate_id=notification.pk,
        topic=settings.KAFKA_NOTIFICATION_TOPIC,
        payload=payload,
        partition_key=payload["tenant_id"],
        status=OutboxEvent.Status.PENDING,
        traceparent=traceparent or "",
    )


def create_notification_with_outbox(*, tenant, recipient, subject, message, idempotency_key, request_hash):
    """Persist a notification and its outbox event atomically in one DB transaction."""
    tracer = get_tracer("eventflow.notifications")
    with tracer.start_as_current_span("db.create_notification_with_outbox") as span:
        traceparent = get_current_traceparent()
        with transaction.atomic():
            notification = Notification.objects.create(
                tenant=tenant,
                recipient=recipient,
                subject=subject,
                message=message,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
            )
            outbox_event = build_notification_outbox_event(notification, traceparent=traceparent)
            outbox_event.save()
        span.set_attribute("eventflow.notification_id", str(notification.pk))
        span.set_attribute("eventflow.event_id", str(outbox_event.id))
        return notification
