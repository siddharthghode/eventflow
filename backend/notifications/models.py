import uuid

from django.db import models
from django.utils import timezone


class Notification(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        DELIVERED = "delivered", "Delivered"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="notifications")
    recipient = models.EmailField(max_length=254)
    subject = models.CharField(max_length=255)
    message = models.TextField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    idempotency_key = models.CharField(max_length=255)
    request_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "idempotency_key"),
                name="unique_notification_idempotency_per_tenant",
            )
        ]

    def __str__(self):
        return f"{self.id} ({self.status})"


class OutboxEvent(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        PUBLISHED = "published", "Published"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="outbox_events")
    event_type = models.CharField(max_length=100)
    aggregate_id = models.UUIDField(db_index=True)
    topic = models.CharField(max_length=255)
    payload = models.JSONField()
    partition_key = models.CharField(max_length=255)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveIntegerField(default=0)
    available_at = models.DateTimeField(default=timezone.now)
    locked_at = models.DateTimeField(null=True, blank=True)
    locked_by = models.CharField(max_length=255, blank=True, default="")
    published_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    # Optional W3C traceparent header captured at enqueue time for end-to-end
    # tracing across PostgreSQL -> outbox relay -> Kafka -> notification worker.
    traceparent = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("event_type", "aggregate_id"),
                condition=models.Q(event_type="notification.created"),
                name="unique_notification_created_outbox_event",
            )
        ]
        indexes = [
            models.Index(
                fields=("available_at", "created_at"),
                name="outbox_pending_poll_idx",
                condition=models.Q(status="pending"),
            ),
            models.Index(
                fields=("locked_at",),
                name="outbox_processing_lock_idx",
                condition=models.Q(status="processing"),
            ),
            models.Index(
                fields=("tenant", "status", "created_at"),
                name="outbox_tenant_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.event_type} {self.id} ({self.status})"


class NotificationDelivery(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        DELIVERED = "delivered", "Delivered"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_id = models.UUIDField(unique=True)
    notification = models.ForeignKey(
        Notification,
        on_delete=models.CASCADE,
        related_name="deliveries",
        null=True,
        blank=True,
    )
    notification_uuid = models.UUIDField(db_index=True)
    tenant = models.ForeignKey(
        "tenants.Tenant",
        on_delete=models.CASCADE,
        related_name="notification_deliveries",
        null=True,
        blank=True,
    )
    tenant_uuid = models.UUIDField(db_index=True)
    provider = models.CharField(max_length=32, default="console")
    provider_message_id = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PROCESSING)
    attempts = models.PositiveIntegerField(default=0)
    next_retry_at = models.DateTimeField(null=True, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    locked_by = models.CharField(max_length=255, blank=True, default="")
    delivered_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(
                fields=("next_retry_at", "created_at"),
                name="delivery_retry_poll_idx",
                condition=models.Q(status="pending"),
            ),
            models.Index(
                fields=("locked_at",),
                name="delivery_processing_lock_idx",
                condition=models.Q(status="processing"),
            ),
            models.Index(
                fields=("tenant", "status", "created_at"),
                name="delivery_tenant_status_idx",
            ),
        ]

    def __str__(self):
        return f"delivery {self.event_id} ({self.status})"
