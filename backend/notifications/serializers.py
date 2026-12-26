from rest_framework import serializers

from notifications.models import Notification


class NotificationCreateSerializer(serializers.Serializer):
    recipient = serializers.EmailField(max_length=254)
    subject = serializers.CharField(max_length=255, trim_whitespace=False)
    message = serializers.CharField(trim_whitespace=False)


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = (
            "id",
            "recipient",
            "subject",
            "message",
            "status",
            "idempotency_key",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class NotificationPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = NotificationSerializer(many=True)


class NotificationSummarySerializer(serializers.Serializer):
    total = serializers.IntegerField()
    pending = serializers.IntegerField()
    processing = serializers.IntegerField()
    delivered = serializers.IntegerField()
    failed = serializers.IntegerField()
