import uuid

from django.conf import settings
from django.db import transaction

from messaging.kafka_events import create_notification_created_event
from notifications.models import Notification, OutboxEvent


def build_notification_outbox_event(notification):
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
    )


def create_notification_with_outbox(*, tenant, recipient, subject, message, idempotency_key, request_hash):
    """Persist a notification and its outbox event atomically in one DB transaction."""
    with transaction.atomic():
        notification = Notification.objects.create(
            tenant=tenant,
            recipient=recipient,
            subject=subject,
            message=message,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
        )
        outbox_event = build_notification_outbox_event(notification)
        outbox_event.save()
    return notification
