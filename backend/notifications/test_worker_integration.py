import os
from threading import Event
from unittest import SkipTest
import uuid

from django.conf import settings
from django.test import TransactionTestCase, override_settings
from kafka import KafkaAdminClient
from kafka.admin import NewTopic
from kafka.errors import KafkaError

from notifications.email_providers import ConsoleEmailProvider
from notifications.models import Notification, NotificationDelivery, OutboxEvent
from notifications.outbox import relay_outbox_batch
from notifications.services import create_notification_with_outbox
from notifications.worker import run_worker_loop
from tenants.models import Tenant


class NotificationWorkerKafkaIntegrationTests(TransactionTestCase):
    """Opt-in E2E test: API service -> Outbox -> Kafka -> Notification Worker."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if os.getenv("EVENTFLOW_KAFKA_INTEGRATION") != "1":
            raise SkipTest("Set EVENTFLOW_KAFKA_INTEGRATION=1 to run end-to-end worker tests.")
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

    def test_full_pipeline_outbox_to_kafka_to_worker_delivery(self):
        topic = f"eventflow.worker.{uuid.uuid4().hex[:12]}"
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

            tenant = Tenant.objects.create(name="Worker E2E Tenant")
            with override_settings(KAFKA_NOTIFICATION_TOPIC=topic):
                notification = create_notification_with_outbox(
                    tenant=tenant,
                    recipient="e2e@example.test",
                    subject="E2E Worker",
                    message="Full pipeline delivery check.",
                    idempotency_key=f"worker-e2e-{uuid.uuid4()}",
                    request_hash="e" * 64,
                )

            outbox = OutboxEvent.objects.get(aggregate_id=notification.pk)
            relay_stats = relay_outbox_batch(batch_size=10, worker_id="e2e-relay")
            self.assertEqual(relay_stats["published"], 1)
            outbox.refresh_from_db()
            self.assertEqual(outbox.status, OutboxEvent.Status.PUBLISHED)

            stop_event = Event()
            outcomes = []

            def on_event(record, outcome):
                outcomes.append(outcome)
                stop_event.set()

            run_worker_loop(
                stop_event,
                mode="consume",
                worker_id="e2e-worker",
                provider=ConsoleEmailProvider(),
                topic=topic,
                group_id=f"eventflow-worker-e2e-{uuid.uuid4().hex[:12]}",
                on_event=on_event,
            )

            self.assertEqual(outcomes, ["delivered"])
            notification.refresh_from_db()
            self.assertEqual(notification.status, Notification.Status.DELIVERED)
            delivery = NotificationDelivery.objects.get(event_id=outbox.id)
            self.assertEqual(delivery.status, NotificationDelivery.Status.DELIVERED)
            self.assertEqual(delivery.notification_id, notification.pk)
            self.assertEqual(delivery.tenant_id, tenant.pk)
            self.assertTrue(delivery.provider_message_id.startswith("console-"))
        finally:
            try:
                if topic_created:
                    admin.delete_topics([topic], timeout_ms=10000)
            except KafkaError:
                pass
            admin.close()
