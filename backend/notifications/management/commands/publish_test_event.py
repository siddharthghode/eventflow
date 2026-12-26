import uuid

from django.core.management.base import BaseCommand, CommandError

from messaging.kafka_client import KafkaPublishError, publish_notification_event
from messaging.kafka_events import EventValidationError, create_notification_created_event


class Command(BaseCommand):
    help = "Publish a safe sample notification.created event to Kafka."

    def add_arguments(self, parser):
        parser.add_argument("--tenant-id", default=None, help="Tenant UUID (generated if omitted).")
        parser.add_argument(
            "--notification-id",
            default=None,
            help="Notification UUID (generated if omitted).",
        )

    def handle(self, *args, **options):
        try:
            event = create_notification_created_event(
                tenant_id=options["tenant_id"] or uuid.uuid4(),
                notification_id=options["notification_id"] or uuid.uuid4(),
            )
            metadata = publish_notification_event(event)
        except (EventValidationError, KafkaPublishError) as error:
            raise CommandError(str(error)) from error

        self.stdout.write(
            self.style.SUCCESS(
                f"Published event {event['event_id']} to {metadata.topic} "
                f"partition {metadata.partition} offset {metadata.offset}."
            )
        )
