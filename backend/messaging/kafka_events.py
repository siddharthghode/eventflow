import json
import uuid
from datetime import datetime

from django.utils import timezone

EVENT_TYPE_NOTIFICATION_CREATED = "notification.created"
EVENT_SCHEMA_VERSION = 1
EVENT_CHANNEL_EMAIL = "email"
EVENT_FIELDS = frozenset(
    {
        "event_id",
        "event_type",
        "schema_version",
        "occurred_at",
        "tenant_id",
        "notification_id",
        "channel",
    }
)


class EventValidationError(ValueError):
    """Raised when a Kafka event does not match the supported schema."""


def _uuid_string(value, field):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as error:
        raise EventValidationError(f"{field} must be a valid UUID.") from error


def validate_notification_event(event):
    if not isinstance(event, dict):
        raise EventValidationError("Event payload must be a JSON object.")
    if set(event) != EVENT_FIELDS:
        missing = EVENT_FIELDS - set(event)
        unknown = set(event) - EVENT_FIELDS
        detail = []
        if missing:
            detail.append(f"missing fields: {', '.join(sorted(missing))}")
        if unknown:
            detail.append(f"unknown fields: {', '.join(sorted(unknown))}")
        raise EventValidationError("Invalid event fields (" + "; ".join(detail) + ").")
    if event["event_type"] != EVENT_TYPE_NOTIFICATION_CREATED:
        raise EventValidationError("Unsupported event_type.")
    if type(event["schema_version"]) is not int or event["schema_version"] != EVENT_SCHEMA_VERSION:
        raise EventValidationError(f"Unsupported schema_version; expected {EVENT_SCHEMA_VERSION}.")
    if event["channel"] != EVENT_CHANNEL_EMAIL:
        raise EventValidationError("Unsupported notification channel.")

    occurred_at = event["occurred_at"]
    if not isinstance(occurred_at, str):
        raise EventValidationError("occurred_at must be an ISO-8601 string.")
    try:
        parsed_time = datetime.fromisoformat(occurred_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise EventValidationError("occurred_at must be a valid ISO-8601 timestamp.") from error
    if parsed_time.utcoffset() is None:
        raise EventValidationError("occurred_at must include a timezone.")

    return {
        "event_id": _uuid_string(event["event_id"], "event_id"),
        "event_type": EVENT_TYPE_NOTIFICATION_CREATED,
        "schema_version": EVENT_SCHEMA_VERSION,
        "occurred_at": parsed_time.isoformat(),
        "tenant_id": _uuid_string(event["tenant_id"], "tenant_id"),
        "notification_id": _uuid_string(event["notification_id"], "notification_id"),
        "channel": EVENT_CHANNEL_EMAIL,
    }


def create_notification_created_event(tenant_id, notification_id, occurred_at=None, event_id=None):
    return validate_notification_event(
        {
            "event_id": str(event_id or uuid.uuid4()),
            "event_type": EVENT_TYPE_NOTIFICATION_CREATED,
            "schema_version": EVENT_SCHEMA_VERSION,
            "occurred_at": (occurred_at or timezone.now()).isoformat(),
            "tenant_id": str(tenant_id),
            "notification_id": str(notification_id),
            "channel": EVENT_CHANNEL_EMAIL,
        }
    )


def serialize_notification_event(event):
    validated = validate_notification_event(event)
    return json.dumps(validated, sort_keys=True, separators=(",", ":")).encode("utf-8")


def deserialize_notification_event(value):
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError as error:
            raise EventValidationError("Event payload must be UTF-8 JSON.") from error
    if not isinstance(value, str):
        raise EventValidationError("Event payload must be UTF-8 JSON bytes or a string.")
    try:
        event = json.loads(value)
    except json.JSONDecodeError as error:
        raise EventValidationError("Event payload is not valid JSON.") from error
    return validate_notification_event(event)
