from django.contrib import admin

from notifications.models import Notification, NotificationDelivery, OutboxEvent


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("id", "tenant", "status", "created_at", "updated_at")
    list_filter = ("status",)
    search_fields = ("id", "idempotency_key")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(OutboxEvent)
class OutboxEventAdmin(admin.ModelAdmin):
    list_display = ("id", "tenant", "event_type", "aggregate_id", "topic", "status", "attempts", "available_at", "published_at")
    list_filter = ("status", "event_type", "topic")
    search_fields = ("id", "aggregate_id", "partition_key")
    readonly_fields = (
        "id",
        "tenant",
        "event_type",
        "aggregate_id",
        "topic",
        "payload",
        "partition_key",
        "status",
        "attempts",
        "available_at",
        "locked_at",
        "locked_by",
        "published_at",
        "last_error",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(NotificationDelivery)
class NotificationDeliveryAdmin(admin.ModelAdmin):
    list_display = (
        "event_id",
        "notification_uuid",
        "tenant_uuid",
        "provider",
        "status",
        "attempts",
        "next_retry_at",
        "delivered_at",
    )
    list_filter = ("status", "provider")
    search_fields = ("event_id", "notification_uuid", "tenant_uuid", "provider_message_id")
    readonly_fields = (
        "id",
        "event_id",
        "notification",
        "notification_uuid",
        "tenant",
        "tenant_uuid",
        "provider",
        "provider_message_id",
        "status",
        "attempts",
        "next_retry_at",
        "locked_at",
        "locked_by",
        "delivered_at",
        "last_error",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
