from datetime import timedelta
from io import StringIO
from threading import Barrier, Thread
from unittest.mock import Mock, patch
import json
import uuid

from botocore.exceptions import ClientError, NoCredentialsError, ReadTimeoutError
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, close_old_connections
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone
from kafka.errors import CommitFailedError
from kafka.structs import TopicPartition

from messaging.kafka_events import create_notification_created_event, serialize_notification_event
from notifications.cache import notification_summary_cache_key
from notifications.email_providers import (
    ConsoleEmailProvider,
    EmailDeliveryResult,
    PermanentEmailDeliveryError,
    SesEmailProvider,
    TransientEmailDeliveryError,
    get_email_provider,
)
from notifications.models import Notification, NotificationDelivery
from notifications.services import create_notification_with_outbox
from notifications.worker import (
    process_due_retries,
    process_kafka_record,
    process_notification_event,
    recover_stale_deliveries,
)
from tenants.models import Tenant


def _make_client_error(code, http_status):
    return ClientError(
        {
            "Error": {"Code": code, "Message": "provider message"},
            "ResponseMetadata": {"HTTPStatusCode": http_status},
        },
        "SendEmail",
    )


class EmailProviderTests(SimpleTestCase):
    def setUp(self):
        self.notification = Mock(
            pk=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            recipient="alice@example.test",
            subject="Hello <World>",
            message="Line 1\n<script>alert(1)</script>",
        )

    def test_console_provider_simulates_delivery_without_logging_pii(self):
        provider = ConsoleEmailProvider()
        with self.assertLogs("notifications.email_providers", level="INFO") as logs:
            result = provider.send(self.notification)

        self.assertEqual(result.provider, "console")
        self.assertTrue(result.message_id.startswith("console-"))
        joined = " ".join(logs.output)
        self.assertNotIn("alice@example.test", joined)
        self.assertNotIn("alert(1)", joined)

    def test_ses_provider_sends_text_and_escaped_html_and_returns_message_id(self):
        client = Mock()
        client.send_email.return_value = {"MessageId": "ses-msg-12345"}
        provider = SesEmailProvider(
            region_name="ap-south-1",
            from_email="no-reply@eventflow.test",
            client=client,
        )

        with self.assertLogs("notifications.email_providers", level="INFO") as logs:
            result = provider.send(self.notification)

        self.assertEqual(result, EmailDeliveryResult(provider="ses", message_id="ses-msg-12345"))
        kwargs = client.send_email.call_args.kwargs
        self.assertEqual(kwargs["Source"], "no-reply@eventflow.test")
        self.assertEqual(kwargs["Destination"], {"ToAddresses": ["alice@example.test"]})
        self.assertEqual(kwargs["Message"]["Body"]["Text"]["Data"], self.notification.message)
        html_body = kwargs["Message"]["Body"]["Html"]["Data"]
        self.assertNotIn("<script>", html_body)
        self.assertIn("&lt;script&gt;", html_body)
        self.assertNotIn("alice@example.test", " ".join(logs.output))

    def test_ses_provider_requires_from_email(self):
        provider = SesEmailProvider(from_email="", client=Mock())
        with self.assertRaises(PermanentEmailDeliveryError):
            provider.send(self.notification)

    def test_ses_provider_classifies_transient_and_permanent_errors(self):
        client = Mock()
        provider = SesEmailProvider(from_email="no-reply@eventflow.test", client=client)

        client.send_email.side_effect = _make_client_error("Throttling", 400)
        with self.assertRaises(TransientEmailDeliveryError):
            provider.send(self.notification)

        client.send_email.side_effect = _make_client_error("ServiceUnavailable", 503)
        with self.assertRaises(TransientEmailDeliveryError):
            provider.send(self.notification)

        client.send_email.side_effect = ReadTimeoutError(endpoint_url="https://email.ap-south-1.amazonaws.com")
        with self.assertRaises(TransientEmailDeliveryError):
            provider.send(self.notification)

        client.send_email.side_effect = _make_client_error("MessageRejected", 400)
        with self.assertRaises(PermanentEmailDeliveryError):
            provider.send(self.notification)

        client.send_email.side_effect = NoCredentialsError()
        with self.assertRaises(PermanentEmailDeliveryError):
            provider.send(self.notification)

    def test_factory_rejects_unknown_provider(self):
        self.assertIsInstance(get_email_provider("console"), ConsoleEmailProvider)
        self.assertIsInstance(get_email_provider("ses"), SesEmailProvider)
        with self.assertRaises(PermanentEmailDeliveryError):
            get_email_provider("unknown")


class NotificationWorkerTests(TestCase):
    def setUp(self):
        cache.clear()
        self.tenant = Tenant.objects.create(name="Worker Tenant")
        self.other_tenant = Tenant.objects.create(name="Other Worker Tenant")
        self.notification = create_notification_with_outbox(
            tenant=self.tenant,
            recipient="recipient@example.test",
            subject="Welcome",
            message="Hello from EventFlow",
            idempotency_key=f"worker-{uuid.uuid4()}",
            request_hash="f" * 64,
        )
        self.event = create_notification_created_event(
            tenant_id=self.tenant.pk,
            notification_id=self.notification.pk,
        )

    def test_successful_console_delivery_updates_statuses_and_invalidates_cache(self):
        key = notification_summary_cache_key(self.tenant.pk)
        cache.set(key, {"total": 1, "pending": 1}, timeout=30)

        with self.captureOnCommitCallbacks(execute=True):
            outcome, should_commit = process_notification_event(
                self.event,
                worker_id="worker-1",
                provider=ConsoleEmailProvider(),
            )

        self.assertEqual(outcome, "delivered")
        self.assertTrue(should_commit)
        self.assertIsNone(cache.get(key))

        self.notification.refresh_from_db()
        self.assertEqual(self.notification.status, Notification.Status.DELIVERED)

        delivery = NotificationDelivery.objects.get(event_id=self.event["event_id"])
        self.assertEqual(delivery.status, NotificationDelivery.Status.DELIVERED)
        self.assertEqual(delivery.provider, "console")
        self.assertTrue(delivery.provider_message_id.startswith("console-"))
        self.assertEqual(delivery.attempts, 1)
        self.assertIsNotNone(delivery.delivered_at)
        self.assertIsNone(delivery.locked_at)
        self.assertEqual(delivery.locked_by, "")

    def test_duplicate_event_is_deduplicated_without_resending(self):
        provider = Mock(name="console")
        provider.name = "console"
        provider.send.return_value = EmailDeliveryResult(provider="console", message_id="msg-1")

        first = process_notification_event(self.event, worker_id="worker-1", provider=provider)
        second = process_notification_event(self.event, worker_id="worker-2", provider=provider)

        # Different event_id pointing at the same already-delivered notification.
        other_event = create_notification_created_event(self.tenant.pk, self.notification.pk)
        third = process_notification_event(other_event, worker_id="worker-2", provider=provider)

        self.assertEqual(first, ("delivered", True))
        self.assertEqual(second, ("duplicate_delivered", True))
        self.assertEqual(third, ("duplicate_delivered", True))
        self.assertEqual(provider.send.call_count, 1)

    def test_notification_not_found_marks_delivery_failed_and_commits(self):
        missing_event = create_notification_created_event(self.tenant.pk, uuid.uuid4())
        provider = Mock()
        provider.name = "console"

        outcome, should_commit = process_notification_event(
            missing_event, worker_id="worker-1", provider=provider
        )

        self.assertEqual(outcome, "not_found")
        self.assertTrue(should_commit)
        provider.send.assert_not_called()
        delivery = NotificationDelivery.objects.get(event_id=missing_event["event_id"])
        self.assertEqual(delivery.status, NotificationDelivery.Status.FAILED)
        self.assertIsNone(delivery.notification_id)
        self.assertIn("not found", delivery.last_error.lower())

    def test_tenant_mismatch_rejects_event_without_touching_notification(self):
        mismatched = create_notification_created_event(
            tenant_id=self.other_tenant.pk,
            notification_id=self.notification.pk,
        )
        provider = Mock()
        provider.name = "console"

        outcome, should_commit = process_notification_event(
            mismatched, worker_id="worker-1", provider=provider
        )

        self.assertEqual(outcome, "tenant_mismatch")
        self.assertTrue(should_commit)
        provider.send.assert_not_called()
        self.notification.refresh_from_db()
        self.assertEqual(self.notification.status, Notification.Status.PENDING)
        delivery = NotificationDelivery.objects.get(event_id=mismatched["event_id"])
        self.assertEqual(delivery.status, NotificationDelivery.Status.FAILED)
        self.assertIn("Tenant mismatch", delivery.last_error)

    def test_invalid_or_unsupported_kafka_record_records_failure_and_commits_offset(self):
        consumer = Mock()
        bad_event_id = str(uuid.uuid4())
        raw = json.dumps(
            {
                "event_id": bad_event_id,
                "event_type": "sms.created",
                "schema_version": 99,
            }
        ).encode("utf-8")
        record = Mock(topic="notification.events", partition=1, offset=4, value=raw)

        with self.assertLogs("notifications.worker", level="ERROR"):
            outcome = process_kafka_record(
                consumer, record, worker_id="worker-1", provider=ConsoleEmailProvider()
            )

        self.assertEqual(outcome, "invalid_event")
        committed = consumer.commit.call_args.kwargs["offsets"]
        self.assertEqual(committed[TopicPartition("notification.events", 1)].offset, 5)
        delivery = NotificationDelivery.objects.get(event_id=bad_event_id)
        self.assertEqual(delivery.status, NotificationDelivery.Status.FAILED)

    def test_transient_failure_schedules_durable_retry_and_commits_offset(self):
        now = timezone.now()
        provider = Mock()
        provider.name = "ses"
        provider.send.side_effect = TransientEmailDeliveryError("SES throttling Bearer secret-tok")

        with self.assertLogs("notifications.worker", level="WARNING"):
            outcome, should_commit = process_notification_event(
                self.event,
                worker_id="worker-1",
                provider=provider,
                now=now,
                max_attempts=3,
                retry_base_seconds=2.0,
                retry_max_seconds=30.0,
                retry_jitter_seconds=0.0,
            )

        self.assertEqual(outcome, "retried")
        self.assertTrue(should_commit)
        delivery = NotificationDelivery.objects.get(event_id=self.event["event_id"])
        self.assertEqual(delivery.status, NotificationDelivery.Status.PENDING)
        self.assertEqual(delivery.attempts, 1)
        self.assertGreaterEqual(delivery.next_retry_at, now + timedelta(seconds=2))
        self.assertNotIn("secret-tok", delivery.last_error)

        # Duplicate Kafka delivery while scheduled does not re-send.
        dup_outcome, dup_commit = process_notification_event(
            self.event, worker_id="worker-2", provider=provider, now=now + timedelta(seconds=1)
        )
        self.assertEqual((dup_outcome, dup_commit), ("already_scheduled", True))
        self.assertEqual(provider.send.call_count, 1)

        # Retry poll before next_retry_at skips it.
        early = process_due_retries(worker_id="worker-2", provider=provider, now=now + timedelta(seconds=1))
        self.assertEqual(early["claimed"], 0)

        # Retry poll once due succeeds.
        provider.send.side_effect = None
        provider.send.return_value = EmailDeliveryResult(provider="ses", message_id="ses-retry-ok")
        stats = process_due_retries(worker_id="worker-2", provider=provider, now=now + timedelta(seconds=5))
        self.assertEqual(stats["delivered"], 1)
        delivery.refresh_from_db()
        self.notification.refresh_from_db()
        self.assertEqual(delivery.status, NotificationDelivery.Status.DELIVERED)
        self.assertEqual(delivery.attempts, 2)
        self.assertEqual(delivery.provider_message_id, "ses-retry-ok")
        self.assertEqual(self.notification.status, Notification.Status.DELIVERED)

    def test_permanent_failure_marks_delivery_and_notification_failed(self):
        provider = Mock()
        provider.name = "ses"
        provider.send.side_effect = PermanentEmailDeliveryError("MessageRejected")

        with self.assertLogs("notifications.worker", level="ERROR"):
            outcome, should_commit = process_notification_event(
                self.event, worker_id="worker-1", provider=provider, max_attempts=5
            )

        self.assertEqual(outcome, "failed")
        self.assertTrue(should_commit)
        delivery = NotificationDelivery.objects.get(event_id=self.event["event_id"])
        self.notification.refresh_from_db()
        self.assertEqual(delivery.status, NotificationDelivery.Status.FAILED)
        self.assertEqual(delivery.attempts, 1)
        self.assertIsNone(delivery.next_retry_at)
        self.assertEqual(self.notification.status, Notification.Status.FAILED)

    def test_max_retry_exhaustion_marks_failed(self):
        now = timezone.now()
        provider = Mock()
        provider.name = "ses"
        provider.send.side_effect = TransientEmailDeliveryError("temporary outage")

        with self.assertLogs("notifications.worker", level="WARNING"):
            process_notification_event(
                self.event,
                worker_id="worker-1",
                provider=provider,
                now=now,
                max_attempts=2,
                retry_base_seconds=1.0,
                retry_jitter_seconds=0.0,
            )
            stats = process_due_retries(
                worker_id="worker-1",
                provider=provider,
                now=now + timedelta(seconds=5),
                max_attempts=2,
                retry_base_seconds=1.0,
                retry_jitter_seconds=0.0,
            )

        self.assertEqual(stats["failed"], 1)
        delivery = NotificationDelivery.objects.get(event_id=self.event["event_id"])
        self.notification.refresh_from_db()
        self.assertEqual(delivery.status, NotificationDelivery.Status.FAILED)
        self.assertEqual(delivery.attempts, 2)
        self.assertEqual(self.notification.status, Notification.Status.FAILED)

    def test_in_progress_event_leaves_offset_uncommitted_and_handles_rebalance_error(self):
        NotificationDelivery.objects.create(
            event_id=self.event["event_id"],
            notification=self.notification,
            notification_uuid=self.notification.pk,
            tenant=self.tenant,
            tenant_uuid=self.tenant.pk,
            status=NotificationDelivery.Status.PROCESSING,
            attempts=1,
            locked_at=timezone.now(),
            locked_by="live-worker",
        )
        consumer = Mock()
        record = Mock(
            topic="notification.events",
            partition=0,
            offset=7,
            value=serialize_notification_event(self.event),
        )
        outcome = process_kafka_record(
            consumer, record, worker_id="other-worker", provider=ConsoleEmailProvider()
        )
        self.assertEqual(outcome, "in_progress")
        consumer.commit.assert_not_called()

        # Rebalance CommitFailedError is handled gracefully.
        fresh_event = create_notification_created_event(self.tenant.pk, self.notification.pk)
        consumer.commit.side_effect = CommitFailedError("rebalance")
        fresh_record = Mock(
            topic="notification.events",
            partition=0,
            offset=8,
            value=serialize_notification_event(fresh_event),
        )
        with self.assertLogs("notifications.worker", level="WARNING"):
            result = process_kafka_record(
                consumer, fresh_record, worker_id="worker-1", provider=ConsoleEmailProvider()
            )
        self.assertEqual(result, "delivered")

    def test_db_failure_after_provider_send_raises_without_committing_offset(self):
        consumer = Mock()
        record = Mock(
            topic="notification.events",
            partition=0,
            offset=2,
            value=serialize_notification_event(self.event),
        )
        with (
            patch("notifications.worker._mark_delivery_succeeded", side_effect=DatabaseError("db down")),
            self.assertLogs("notifications.worker", level="ERROR"),
        ):
            with self.assertRaises(DatabaseError):
                process_kafka_record(
                    consumer, record, worker_id="worker-1", provider=ConsoleEmailProvider()
                )
        consumer.commit.assert_not_called()

    def test_stale_delivery_recovery_requeues_or_fails_and_command_runs_once(self):
        now = timezone.now()
        stale = NotificationDelivery.objects.create(
            event_id=self.event["event_id"],
            notification=self.notification,
            notification_uuid=self.notification.pk,
            tenant=self.tenant,
            tenant_uuid=self.tenant.pk,
            status=NotificationDelivery.Status.PROCESSING,
            attempts=1,
            locked_at=now - timedelta(seconds=120),
            locked_by="crashed-worker",
        )
        with self.assertLogs("notifications.worker", level="WARNING"):
            recovered = recover_stale_deliveries(
                now=now,
                lock_timeout_seconds=60.0,
                max_attempts=5,
                retry_base_seconds=1.0,
                retry_jitter_seconds=0.0,
            )
        self.assertEqual(recovered, 1)
        stale.refresh_from_db()
        self.assertEqual(stale.status, NotificationDelivery.Status.PENDING)
        self.assertIsNone(stale.locked_at)

        # Exhausted stale claim transitions notification & delivery to failed.
        stale.status = NotificationDelivery.Status.PROCESSING
        stale.attempts = 5
        stale.locked_at = now - timedelta(seconds=120)
        stale.locked_by = "crashed-worker"
        stale.save()
        with self.assertLogs("notifications.worker", level="WARNING"):
            recover_stale_deliveries(now=now, lock_timeout_seconds=60.0, max_attempts=5)
        stale.refresh_from_db()
        self.notification.refresh_from_db()
        self.assertEqual(stale.status, NotificationDelivery.Status.FAILED)
        self.assertEqual(self.notification.status, Notification.Status.FAILED)

        # Management command validation & retry-once mode.
        with self.assertRaises(CommandError):
            call_command("run_notification_worker", "--once")
        stdout = StringIO()
        call_command("run_notification_worker", "--mode", "retry", "--once", stdout=stdout)
        self.assertIn("Retry batch complete", stdout.getvalue())


class NotificationWorkerConcurrencyTests(TransactionTestCase):
    def test_concurrent_workers_deliver_duplicate_event_only_once(self):
        tenant = Tenant.objects.create(name="Concurrent Worker Tenant")
        notification = create_notification_with_outbox(
            tenant=tenant,
            recipient="concurrent@example.test",
            subject="Race test",
            message="Body",
            idempotency_key="race-1",
            request_hash="c" * 64,
        )
        event = create_notification_created_event(tenant.pk, notification.pk)

        send_count = 0
        barrier = Barrier(2)
        outcomes = {}
        errors = []

        class CountingProvider:
            name = "console"

            def send(self, notif):
                nonlocal send_count
                send_count += 1
                return EmailDeliveryResult(provider="console", message_id=f"msg-{send_count}")

        def worker(worker_id):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                outcomes[worker_id] = process_notification_event(
                    event, worker_id=worker_id, provider=CountingProvider()
                )
            except Exception as error:
                errors.append(error)
            finally:
                close_old_connections()

        threads = [
            Thread(target=worker, args=("worker-a",)),
            Thread(target=worker, args=("worker-b",)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(errors, [])
        self.assertEqual(send_count, 1)
        self.assertEqual(NotificationDelivery.objects.filter(event_id=event["event_id"]).count(), 1)
        notification.refresh_from_db()
        self.assertEqual(notification.status, Notification.Status.DELIVERED)
        statuses = {outcomes["worker-a"][0], outcomes["worker-b"][0]}
        self.assertIn("delivered", statuses)
        self.assertTrue(statuses & {"in_progress", "duplicate_delivered"})
