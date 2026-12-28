import signal
from threading import Event

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from kafka.errors import KafkaError

from notifications.email_providers import PermanentEmailDeliveryError, get_email_provider
from notifications.outbox import default_worker_id
from notifications.worker import process_due_retries, run_worker_loop
from observability.metrics import start_metrics_http_server
from observability.tracing import init_tracing


class Command(BaseCommand):
    help = "Run an independent Kafka notification worker with email delivery and durable retries."

    def add_arguments(self, parser):
        parser.add_argument(
            "--mode",
            choices=("all", "consume", "retry"),
            default="all",
            help="Worker mode: consume+retry (default), consume only, or retry only.",
        )
        parser.add_argument(
            "--provider",
            choices=("console", "ses"),
            default=None,
            help="Override EMAIL_PROVIDER for this worker process.",
        )
        parser.add_argument(
            "--topic",
            default=None,
            help="Override Kafka topic.",
        )
        parser.add_argument(
            "--group-id",
            default=None,
            help="Override Kafka consumer group ID.",
        )
        parser.add_argument(
            "--max-attempts",
            type=int,
            default=settings.NOTIFICATION_MAX_ATTEMPTS,
            help="Maximum delivery attempts before marking a notification failed.",
        )
        parser.add_argument(
            "--lock-timeout",
            type=float,
            default=settings.NOTIFICATION_DELIVERY_LOCK_TIMEOUT_SECONDS,
            help="Seconds after which a processing delivery claim is treated as stale.",
        )
        parser.add_argument(
            "--retry-batch-size",
            type=int,
            default=settings.NOTIFICATION_RETRY_BATCH_SIZE,
            help="Maximum number of due retries claimed per poll.",
        )
        parser.add_argument(
            "--retry-interval",
            type=float,
            default=settings.NOTIFICATION_RETRY_POLL_INTERVAL_SECONDS,
            help="Seconds between retry polls in retry-only mode.",
        )
        parser.add_argument(
            "--worker-id",
            default=None,
            help="Optional worker identifier stored in locked_by while claiming deliveries.",
        )
        parser.add_argument(
            "--once",
            action="store_true",
            help="In retry mode, run one retry/recovery batch and exit.",
        )

    def handle(self, *args, **options):
        if options["max_attempts"] < 1:
            raise CommandError("--max-attempts must be at least 1.")
        if options["lock_timeout"] <= 0:
            raise CommandError("--lock-timeout must be greater than 0.")
        if options["retry_batch_size"] < 1:
            raise CommandError("--retry-batch-size must be at least 1.")
        if options["retry_interval"] < 0:
            raise CommandError("--retry-interval must be 0 or greater.")

        try:
            provider = get_email_provider(options["provider"])
        except PermanentEmailDeliveryError as error:
            raise CommandError(str(error)) from error

        worker_id = options["worker_id"] or default_worker_id()
        init_tracing(service_name="eventflow-notification-worker")
        if options["once"]:
            if options["mode"] != "retry":
                raise CommandError("--once is only supported with --mode retry.")
            try:
                stats = process_due_retries(
                    worker_id=worker_id,
                    provider=provider,
                    batch_size=options["retry_batch_size"],
                    max_attempts=options["max_attempts"],
                    lock_timeout_seconds=options["lock_timeout"],
                )
            except DatabaseError as error:
                raise CommandError(f"Retry batch failed: {error}") from error
            self.stdout.write(
                f"Retry batch complete: recovered={stats['recovered']} "
                f"claimed={stats['claimed']} delivered={stats['delivered']} "
                f"retried={stats['retried']} failed={stats['failed']}"
            )
            return

        start_metrics_http_server(settings.NOTIFICATION_WORKER_METRICS_PORT)
        stop_event = Event()
        previous_handlers = {}

        def request_stop(signum, frame):
            stop_event.set()

        for signal_number in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signal_number] = signal.getsignal(signal_number)
            signal.signal(signal_number, request_stop)

        def report_event(record, outcome):
            self.stdout.write(
                f"Processed {record.topic}[{record.partition}]@{record.offset}: {outcome}"
            )

        def report_retries(stats):
            self.stdout.write(
                f"Retry batch: recovered={stats['recovered']} claimed={stats['claimed']} "
                f"delivered={stats['delivered']} retried={stats['retried']} failed={stats['failed']}"
            )

        self.stdout.write(
            f"Notification worker {worker_id} started (mode={options['mode']}, "
            f"provider={provider.name}, max_attempts={options['max_attempts']}, "
            f"lock_timeout={options['lock_timeout']}s)."
        )
        try:
            run_worker_loop(
                stop_event,
                mode=options["mode"],
                worker_id=worker_id,
                provider=provider,
                topic=options["topic"],
                group_id=options["group_id"],
                max_attempts=options["max_attempts"],
                lock_timeout_seconds=options["lock_timeout"],
                retry_batch_size=options["retry_batch_size"],
                retry_poll_interval=options["retry_interval"],
                on_event=report_event,
                on_retry_stats=report_retries,
            )
        except (DatabaseError, KafkaError, OSError) as error:
            raise CommandError(f"Notification worker stopped: {error}") from error
        finally:
            for signal_number, previous_handler in previous_handlers.items():
                signal.signal(signal_number, previous_handler)
            self.stdout.write("Notification worker stopped cleanly.")
