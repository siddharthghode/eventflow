import os
from threading import Event
from unittest import SkipTest
import uuid

from django.conf import settings
from django.test import TransactionTestCase, override_settings
from kafka import KafkaAdminClient
from kafka.admin import NewTopic
from kafka.errors import KafkaError

from messaging.kafka_client import consume_events
from notifications.models import Notification, OutboxEvent
from notifications.outbox import relay_outbox_batch
from notifications.services import create_notification_with_outbox
from tenants.models import Tenant


class OutboxKafkaIntegrationTests(TransactionTestCase):
    """Opt-in end-to-end PostgreSQL + Outbox + Kafka integration test."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if os.getenv("EVENTFLOW_KAFKA_INTEGRATION") != "1":
            raise SkipTest("Set EVENTFLOW_KAFKA_INTEGRATION=1 to run end-to-end outbox tests.")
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

    def test_create_relay_and_consume_notification_event_end_to_end(self):
        topic = f"eventflow.outbox.{uuid.uuid4().hex[:12]}"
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

            tenant = Tenant.objects.create(name="Integration Tenant")
            with override_settings(KAFKA_NOTIFICATION_TOPIC=topic):
                notification = create_notification_with_outbox(
                    tenant=tenant,
                    recipient="integration@example.test",
                    subject="Outbox E2E",
                    message="Testing end-to-end outbox relay.",
                    idempotency_key=f"e2e-{uuid.uuid4()}",
                    request_hash="a" * 64,
                )

            outbox = OutboxEvent.objects.get(aggregate_id=notification.pk)
            self.assertEqual(outbox.status, OutboxEvent.Status.PENDING)
            self.assertEqual(outbox.topic, topic)

            stats = relay_outbox_batch(batch_size=10, worker_id="integration-relay")
            self.assertEqual(stats["published"], 1)

            outbox.refresh_from_db()
            self.assertEqual(outbox.status, OutboxEvent.Status.PUBLISHED)
            self.assertIsNotNone(outbox.published_at)
            self.assertEqual(outbox.attempts, 1)

            received = []
            stop_event = Event()

            def capture(event):
                received.append(event)
                stop_event.set()

            consume_events(
                capture,
                stop_event,
                topic=topic,
                group_id=f"eventflow-outbox-e2e-{uuid.uuid4().hex[:12]}",
            )
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]["event_id"], str(outbox.id))
            self.assertEqual(received[0]["notification_id"], str(notification.pk))
            self.assertEqual(received[0]["tenant_id"], str(tenant.pk))
            self.assertNotIn("recipient", received[0])
            self.assertNotIn("message", received[0])
        finally:
            try:
                if topic_created:
                    admin.delete_topics([topic], timeout_ms=10000)
            except KafkaError:
                pass
            admin.close()
