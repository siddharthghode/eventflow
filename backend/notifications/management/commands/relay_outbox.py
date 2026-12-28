import signal
from threading import Event

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from kafka.errors import KafkaError

from notifications.outbox import default_worker_id, relay_outbox_batch
from observability.metrics import BacklogRefresher, start_metrics_http_server
from observability.tracing import init_tracing


class Command(BaseCommand):
    help = "Poll pending outbox events and publish them to Kafka with retries and locking."

    def add_arguments(self, parser):
        parser.add_argument(
            "--batch-size",
            type=int,
            default=settings.OUTBOX_BATCH_SIZE,
            help="Maximum number of pending events claimed per batch.",
        )
        parser.add_argument(
            "--poll-interval",
            type=float,
            default=settings.OUTBOX_POLL_INTERVAL_SECONDS,
            help="Seconds to wait between idle poll cycles.",
        )
        parser.add_argument(
            "--max-attempts",
            type=int,
            default=settings.OUTBOX_MAX_ATTEMPTS,
            help="Maximum publish attempts before marking an event failed.",
        )
        parser.add_argument(
            "--lock-timeout",
            type=float,
            default=settings.OUTBOX_LOCK_TIMEOUT_SECONDS,
            help="Seconds after which a processing claim is treated as stale and recovered.",
        )
        parser.add_argument(
            "--worker-id",
            default=None,
            help="Optional worker identifier stored in locked_by while claiming events.",
        )
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process at most one batch and exit.",
        )

    def handle(self, *args, **options):
        batch_size = options["batch_size"]
        poll_interval = options["poll_interval"]
        max_attempts = options["max_attempts"]
        lock_timeout = options["lock_timeout"]
        if batch_size < 1:
            raise CommandError("--batch-size must be at least 1.")
        if poll_interval < 0:
            raise CommandError("--poll-interval must be 0 or greater.")
        if max_attempts < 1:
            raise CommandError("--max-attempts must be at least 1.")
        if lock_timeout <= 0:
            raise CommandError("--lock-timeout must be greater than 0.")

        worker_id = options["worker_id"] or default_worker_id()
        init_tracing(service_name="eventflow-outbox-relay")
        backlog_refresher = BacklogRefresher(settings.METRICS_BACKLOG_REFRESH_SECONDS)
        if not options["once"]:
            start_metrics_http_server(settings.OUTBOX_RELAY_METRICS_PORT)
            backlog_refresher.maybe_refresh()
        stop_event = Event()
        previous_handlers = {}

        def request_stop(signum, frame):
            stop_event.set()

        for signal_number in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signal_number] = signal.getsignal(signal_number)
            signal.signal(signal_number, request_stop)

        self.stdout.write(
            f"Outbox relay {worker_id} started (batch_size={batch_size}, "
            f"poll_interval={poll_interval}s, max_attempts={max_attempts}, "
            f"lock_timeout={lock_timeout}s)."
        )

        try:
            while not stop_event.is_set():
                if not options["once"]:
                    backlog_refresher.maybe_refresh()
                try:
                    stats = relay_outbox_batch(
                        batch_size=batch_size,
                        worker_id=worker_id,
                        max_attempts=max_attempts,
                        lock_timeout_seconds=lock_timeout,
                    )
                except (DatabaseError, KafkaError, OSError) as error:
                    self.stderr.write(self.style.ERROR(f"Relay batch error: {error}"))
                    if options["once"]:
                        raise CommandError(f"Outbox relay failed: {error}") from error
                    stop_event.wait(poll_interval)
                    continue

                if any(stats.values()):
                    self.stdout.write(
                        f"Batch complete: recovered={stats['recovered']} "
                        f"claimed={stats['claimed']} published={stats['published']} "
                        f"retried={stats['retried']} failed={stats['failed']}"
                    )

                if options["once"]:
                    return

                if stats["claimed"] < batch_size:
                    stop_event.wait(poll_interval)
        finally:
            for signal_number, previous_handler in previous_handlers.items():
                signal.signal(signal_number, previous_handler)
            self.stdout.write("Outbox relay stopped cleanly.")
