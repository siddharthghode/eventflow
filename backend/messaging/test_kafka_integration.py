import os
import uuid
from threading import Event
from unittest import SkipTest

from django.conf import settings
from django.test import SimpleTestCase
from kafka import KafkaAdminClient
from kafka.admin import NewTopic
from kafka.errors import KafkaError

from messaging.kafka_client import consume_events, publish_notification_event
from messaging.kafka_events import create_notification_created_event


class KafkaIntegrationTests(SimpleTestCase):
    """Opt-in broker integration tests; set EVENTFLOW_KAFKA_INTEGRATION=1."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if os.getenv("EVENTFLOW_KAFKA_INTEGRATION") != "1":
            raise SkipTest("Set EVENTFLOW_KAFKA_INTEGRATION=1 to use a real Kafka broker.")
        probe = None
        try:
            probe = KafkaAdminClient(
                bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
                request_timeout_ms=settings.KAFKA_REQUEST_TIMEOUT_MS,
                bootstrap_timeout_ms=settings.KAFKA_BOOTSTRAP_TIMEOUT_MS,
            )
            probe.list_topics()
        except KafkaError as error:
            raise SkipTest(f"Kafka integration broker is unavailable: {error}") from error
        finally:
            if probe is not None:
                probe.close()

    def test_publish_and_consume_event_with_real_broker(self):
        topic = f"eventflow.integration.{uuid.uuid4().hex[:12]}"
        admin = KafkaAdminClient(
            bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
            request_timeout_ms=settings.KAFKA_REQUEST_TIMEOUT_MS,
            bootstrap_timeout_ms=settings.KAFKA_BOOTSTRAP_TIMEOUT_MS,
        )
        topic_created = False
        try:
            response = admin.create_topics(
                [NewTopic(name=topic, num_partitions=1, replication_factor=1)],
                timeout_ms=10000,
                wait_for_metadata=True,
            )
            self.assertEqual(response["topics"][0]["error_code"], 0)
            topic_created = True

            event = create_notification_created_event(uuid.uuid4(), uuid.uuid4())
            received = []
            metadata = publish_notification_event(event, topic=topic)
            self.assertEqual(metadata.topic, topic)

            def capture(message):
                received.append(message)
                stop_event.set()

            stop_event = Event()
            consume_events(
                capture,
                stop_event,
                topic=topic,
                group_id=f"eventflow-integration-{uuid.uuid4().hex[:12]}",
            )
            self.assertEqual(received, [event])
        finally:
            try:
                if topic_created:
                    admin.delete_topics([topic], timeout_ms=10000)
            except KafkaError:
                pass
            admin.close()
