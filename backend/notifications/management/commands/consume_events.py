import json
import signal
from threading import Event

from django.core.management.base import BaseCommand, CommandError
from kafka.errors import KafkaError

from messaging.kafka_client import consume_events


class Command(BaseCommand):
    help = "Consume notification events, validate them, display safe event fields, and commit offsets."

    def handle(self, *args, **options):
        stop_event = Event()
        previous_handlers = {}

        def request_stop(signum, frame):
            stop_event.set()

        for signal_number in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signal_number] = signal.getsignal(signal_number)
            signal.signal(signal_number, request_stop)

        def display_event(event):
            self.stdout.write(json.dumps(event, sort_keys=True))

        try:
            self.stdout.write("Listening for Kafka notification events; Ctrl-C stops cleanly.")
            consume_events(display_event, stop_event)
        except (KafkaError, OSError, ValueError) as error:
            raise CommandError(f"Kafka event consumption stopped: {error}") from error
        finally:
            for signal_number, previous_handler in previous_handlers.items():
                signal.signal(signal_number, previous_handler)
