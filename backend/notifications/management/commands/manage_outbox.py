import json
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count

from notifications.models import OutboxEvent
from notifications.outbox import requeue_failed_events


class Command(BaseCommand):
    help = "Inspect outbox event counts/rows and manually retry failed events."

    def add_arguments(self, parser):
        parser.add_argument(
            "--status",
            choices=[choice.value for choice in OutboxEvent.Status],
            default=None,
            help="Filter listed events by status.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=20,
            help="Maximum number of events to list or retry.",
        )
        parser.add_argument(
            "--retry-failed",
            action="store_true",
            help="Reset failed events back to pending for relay pickup.",
        )
        parser.add_argument(
            "--retry-id",
            default=None,
            help="Reset a single failed event UUID back to pending.",
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit < 1:
            raise CommandError("--limit must be at least 1.")

        if options["retry_failed"] and options["retry_id"]:
            raise CommandError("Specify either --retry-failed or --retry-id, not both.")

        if options["retry_id"]:
            try:
                event_id = uuid.UUID(options["retry_id"])
            except ValueError as error:
                raise CommandError("--retry-id must be a valid UUID.") from error
            count = requeue_failed_events(event_id=event_id, limit=1)
            if count == 0:
                raise CommandError(f"No failed outbox event found with id {event_id}.")
            self.stdout.write(self.style.SUCCESS(f"Requeued failed outbox event {event_id}."))
            return

        if options["retry_failed"]:
            count = requeue_failed_events(limit=limit)
            self.stdout.write(self.style.SUCCESS(f"Requeued {count} failed outbox event(s)."))
            return

        counts = {
            choice.value: 0
            for choice in OutboxEvent.Status
        }
        for row in OutboxEvent.objects.values("status").annotate(total=Count("id")):
            counts[row["status"]] = row["total"]

        queryset = OutboxEvent.objects.all()
        if options["status"]:
            queryset = queryset.filter(status=options["status"])
        events = queryset.order_by("-created_at")[:limit]

        items = [
            {
                "id": str(event.id),
                "tenant_id": str(event.tenant_id),
                "aggregate_id": str(event.aggregate_id),
                "event_type": event.event_type,
                "topic": event.topic,
                "status": event.status,
                "attempts": event.attempts,
                "available_at": event.available_at.isoformat(),
                "published_at": event.published_at.isoformat() if event.published_at else None,
                "last_error": event.last_error,
            }
            for event in events
        ]
        self.stdout.write(json.dumps({"counts": counts, "events": items}, indent=2))
