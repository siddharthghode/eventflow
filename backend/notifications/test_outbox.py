from datetime import timedelta
from io import StringIO
from threading import Barrier, Thread
from unittest.mock import Mock, patch
import json
import uuid

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, IntegrityError, close_old_connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from kafka.errors import KafkaConnectionError
from rest_framework import status
from rest_framework.test import APITestCase

from messaging.kafka_client import KafkaPublishError
from messaging.kafka_events import EventValidationError, validate_notification_event
from notifications.cache import notification_summary_cache_key
from notifications.models import Notification, OutboxEvent
from notifications.outbox import (
    calculate_retry_delay_seconds,
    claim_pending_events,
    recover_stale_processing_events,
    relay_outbox_batch,
    requeue_failed_events,
    sanitize_error_message,
)
from notifications.services import build_notification_outbox_event
from tenants.models import Membership, Tenant

User = get_user_model()


class NotificationOutboxAPITests(APITestCase):
    password = "A-long-test-password-739!"
    payload = {
        "recipient": "customer@example.test",
        "subject": "Welcome",
        "message": "Your secret onboarding code is 123456.",
    }

    def setUp(self):
        self.rate_limit_patch = patch(
            "notifications.views.consume_notification_create_token",
            return_value={"allowed": True, "limit": 60, "remaining": 59, "retry_after": 60},
        )
        self.rate_limit_patch.start()
        self.addCleanup(self.rate_limit_patch.stop)
        cache.clear()
        self.owner = User.objects.create_user(
            username="outbox-owner", email="owner@example.test", password=self.password
        )
        self.tenant = Tenant.objects.create(name="Outbox Tenant One")
        Membership.objects.create(tenant=self.tenant, user=self.owner, role=Membership.Role.OWNER)
        self.other_user = User.objects.create_user(
            username="outbox-other", email="other@example.test", password=self.password
        )
        self.other_tenant = Tenant.objects.create(name="Outbox Tenant Two")
        Membership.objects.create(
            tenant=self.other_tenant, user=self.other_user, role=Membership.Role.OWNER
        )

    def _access_token(self, user):
        response = self.client.post(
            "/api/auth/token/",
            {"username": user.username, "password": self.password},
            format="json",
        )
        return response.data["access"]

    def _create_notification(self, tenant, user, idempotency_key="outbox-key-1", payload=None):
        return self.client.post(
            "/api/notifications/",
            payload or self.payload,
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self._access_token(user)}",
            HTTP_X_TENANT_ID=str(tenant.pk),
            HTTP_IDEMPOTENCY_KEY=idempotency_key,
        )

    @patch("messaging.kafka_client.KafkaProducer")
    @patch("messaging.kafka_client.publish_notification_event")
    def test_notification_and_outbox_event_created_together_without_kafka_call(
        self, mock_publish, mock_producer
    ):
        response = self._create_notification(self.tenant, self.owner)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        notification = Notification.objects.get(pk=response.data["id"])
        outbox = OutboxEvent.objects.get(aggregate_id=notification.pk)

        self.assertEqual(outbox.tenant_id, self.tenant.pk)
        self.assertEqual(outbox.status, OutboxEvent.Status.PENDING)
        self.assertEqual(outbox.attempts, 0)
        self.assertEqual(outbox.event_type, "notification.created")
        self.assertEqual(outbox.partition_key, str(self.tenant.pk))
        self.assertEqual(outbox.payload["event_id"], str(outbox.id))
        self.assertEqual(outbox.payload["notification_id"], str(notification.pk))
        self.assertEqual(outbox.payload["tenant_id"], str(self.tenant.pk))
        validate_notification_event(outbox.payload)

        for sensitive_key in ("recipient", "subject", "message", "api_key", "password"):
            self.assertNotIn(sensitive_key, outbox.payload)

        mock_publish.assert_not_called()
        mock_producer.assert_not_called()

    def test_notification_rolls_back_when_outbox_creation_fails(self):
        cache_key = notification_summary_cache_key(self.tenant.pk)
        cache.set(cache_key, {"total": 0}, timeout=30)

        with patch(
            "notifications.services.build_notification_outbox_event",
            side_effect=RuntimeError("outbox failure"),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                with self.assertRaisesRegex(RuntimeError, "outbox failure"):
                    self._create_notification(self.tenant, self.owner)

        self.assertEqual(Notification.objects.count(), 0)
        self.assertEqual(OutboxEvent.objects.count(), 0)
        self.assertEqual(cache.get(cache_key), {"total": 0})

    def test_idempotent_replay_does_not_duplicate_outbox_event(self):
        first = self._create_notification(self.tenant, self.owner, idempotency_key="dup-key")
        second = self._create_notification(self.tenant, self.owner, idempotency_key="dup-key")
        conflict = self._create_notification(
            self.tenant,
            self.owner,
            idempotency_key="dup-key",
            payload={**self.payload, "subject": "Changed subject"},
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(conflict.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Notification.objects.filter(tenant=self.tenant).count(), 1)
        self.assertEqual(OutboxEvent.objects.filter(tenant=self.tenant).count(), 1)

    def test_cross_tenant_events_are_isolated(self):
        first = self._create_notification(self.tenant, self.owner, idempotency_key="shared")
        second = self._create_notification(
            self.other_tenant, self.other_user, idempotency_key="shared"
        )

        first_event = OutboxEvent.objects.get(aggregate_id=first.data["id"])
        second_event = OutboxEvent.objects.get(aggregate_id=second.data["id"])

        self.assertEqual(first_event.tenant_id, self.tenant.pk)
        self.assertEqual(first_event.partition_key, str(self.tenant.pk))
        self.assertEqual(second_event.tenant_id, self.other_tenant.pk)
        self.assertEqual(second_event.partition_key, str(self.other_tenant.pk))
        self.assertNotEqual(first_event.id, second_event.id)

        # Outbox is never exposed via HTTP APIs.
        for path in ("/api/outbox/", "/api/notifications/outbox/"):
            response = self.client.get(
                path,
                HTTP_AUTHORIZATION=f"Bearer {self._access_token(self.owner)}",
                HTTP_X_TENANT_ID=str(self.tenant.pk),
            )
            self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unique_constraint_blocks_duplicate_notification_created_outbox_row(self):
        response = self._create_notification(self.tenant, self.owner)
        notification = Notification.objects.get(pk=response.data["id"])

        duplicate = build_notification_outbox_event(notification)
        with self.assertRaises(IntegrityError):
            duplicate.save()


class OutboxRelayUnitTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Relay Tenant")
        self.notification = Notification.objects.create(
            tenant=self.tenant,
            recipient="user@example.test",
            subject="Subject",
            message="Body",
            idempotency_key=f"relay-{uuid.uuid4()}",
            request_hash="0" * 64,
        )
        self.outbox = build_notification_outbox_event(self.notification)
        self.outbox.save()

    def test_successful_relay_marks_event_published(self):
        publisher = Mock()
        now = timezone.now()

        stats = relay_outbox_batch(
            worker_id="worker-1",
            publisher=publisher,
            producer=Mock(),
            now=now,
        )

        self.assertEqual(stats, {"recovered": 0, "claimed": 1, "published": 1, "retried": 0, "failed": 0})
        publisher.assert_called_once()
        published_payload = publisher.call_args.args[0]
        self.assertEqual(published_payload["event_id"], str(self.outbox.id))
        self.assertEqual(publisher.call_args.kwargs["topic"], self.outbox.topic)

        self.outbox.refresh_from_db()
        self.assertEqual(self.outbox.status, OutboxEvent.Status.PUBLISHED)
        self.assertEqual(self.outbox.attempts, 1)
        self.assertIsNotNone(self.outbox.published_at)
        self.assertIsNone(self.outbox.locked_at)
        self.assertEqual(self.outbox.locked_by, "")
        self.assertEqual(self.outbox.last_error, "")

    def test_transient_failure_schedules_retry_with_sanitized_error_and_stable_event_id(self):
        seen_event_ids = []
        now = timezone.now()

        def failing_publisher(payload, *, topic, producer):
            seen_event_ids.append(payload["event_id"])
            raise KafkaPublishError("Broker down; Bearer secret-jwt api_key=ef_abc_123\nline2")

        with self.assertLogs("notifications.outbox", level="WARNING"):
            stats = relay_outbox_batch(
                worker_id="worker-1",
                max_attempts=3,
                backoff_base_seconds=2.0,
                backoff_max_seconds=30.0,
                backoff_jitter_seconds=0.0,
                publisher=failing_publisher,
                producer=Mock(),
                now=now,
            )

        self.assertEqual(stats, {"recovered": 0, "claimed": 1, "published": 0, "retried": 1, "failed": 0})
        self.outbox.refresh_from_db()
        self.assertEqual(self.outbox.status, OutboxEvent.Status.PENDING)
        self.assertEqual(self.outbox.attempts, 1)
        self.assertIsNone(self.outbox.published_at)
        self.assertIsNone(self.outbox.locked_at)
        self.assertEqual(self.outbox.locked_by, "")
        self.assertGreaterEqual(self.outbox.available_at, now + timedelta(seconds=2))
        self.assertNotIn("secret-jwt", self.outbox.last_error)
        self.assertNotIn("ef_abc_123", self.outbox.last_error)
        self.assertNotIn("\n", self.outbox.last_error)

        # Not eligible before available_at.
        early_stats = relay_outbox_batch(
            worker_id="worker-1",
            publisher=Mock(),
            producer=Mock(),
            now=now + timedelta(seconds=1),
        )
        self.assertEqual(early_stats["claimed"], 0)

        # Retry succeeds with the exact same event_id.
        def succeeding_publisher(payload, *, topic, producer):
            seen_event_ids.append(payload["event_id"])

        retry_stats = relay_outbox_batch(
            worker_id="worker-1",
            publisher=succeeding_publisher,
            producer=Mock(),
            now=now + timedelta(seconds=5),
        )
        self.assertEqual(retry_stats["published"], 1)
        self.assertEqual(seen_event_ids, [str(self.outbox.id), str(self.outbox.id)])
        self.outbox.refresh_from_db()
        self.assertEqual(self.outbox.status, OutboxEvent.Status.PUBLISHED)
        self.assertEqual(self.outbox.attempts, 2)

    def test_exhausting_max_attempts_marks_event_failed_and_stops_retrying(self):
        now = timezone.now()
        publisher = Mock(side_effect=KafkaPublishError("Kafka unavailable"))

        with self.assertLogs("notifications.outbox", level="WARNING"):
            relay_outbox_batch(
                max_attempts=2,
                backoff_base_seconds=1.0,
                backoff_jitter_seconds=0.0,
                publisher=publisher,
                producer=Mock(),
                now=now,
            )
            stats = relay_outbox_batch(
                max_attempts=2,
                backoff_base_seconds=1.0,
                backoff_jitter_seconds=0.0,
                publisher=publisher,
                producer=Mock(),
                now=now + timedelta(seconds=5),
            )

        self.assertEqual(stats["failed"], 1)
        self.outbox.refresh_from_db()
        self.assertEqual(self.outbox.status, OutboxEvent.Status.FAILED)
        self.assertEqual(self.outbox.attempts, 2)

        # Further relay runs ignore failed events.
        subsequent = relay_outbox_batch(
            publisher=Mock(),
            producer=Mock(),
            now=now + timedelta(minutes=5),
        )
        self.assertEqual(subsequent["claimed"], 0)

        # Manual requeue resets status while preserving event_id.
        requeued = requeue_failed_events(event_id=self.outbox.id, now=now + timedelta(minutes=6))
        self.assertEqual(requeued, 1)
        self.outbox.refresh_from_db()
        self.assertEqual(self.outbox.status, OutboxEvent.Status.PENDING)
        self.assertEqual(self.outbox.attempts, 0)
        self.assertEqual(self.outbox.payload["event_id"], str(self.outbox.id))

    def test_invalid_payload_fails_permanently_without_retrying(self):
        publisher = Mock(side_effect=EventValidationError("Unsupported schema_version"))
        with self.assertLogs("notifications.outbox", level="ERROR"):
            stats = relay_outbox_batch(
                max_attempts=5,
                publisher=publisher,
                producer=Mock(),
            )
        self.assertEqual(stats["failed"], 1)
        self.outbox.refresh_from_db()
        self.assertEqual(self.outbox.status, OutboxEvent.Status.FAILED)
        self.assertEqual(self.outbox.attempts, 1)

    @patch("notifications.outbox.create_producer", side_effect=KafkaConnectionError("broker offline"))
    def test_producer_init_failure_releases_claimed_events(self, mock_create_producer):
        now = timezone.now()
        with self.assertLogs("notifications.outbox", level="WARNING"):
            stats = relay_outbox_batch(
                max_attempts=3,
                backoff_base_seconds=2.0,
                backoff_jitter_seconds=0.0,
                now=now,
            )
        self.assertEqual(stats["claimed"], 1)
        self.assertEqual(stats["retried"], 1)
        self.outbox.refresh_from_db()
        self.assertEqual(self.outbox.status, OutboxEvent.Status.PENDING)
        self.assertIsNone(self.outbox.locked_at)
        self.assertEqual(self.outbox.locked_by, "")
        self.assertIn("KafkaConnectionError", self.outbox.last_error)

    def test_db_failure_after_kafka_ack_raises_and_leaves_event_for_recovery(self):
        publisher = Mock()
        with (
            patch("notifications.outbox.mark_event_published", side_effect=DatabaseError("db lost")),
            self.assertLogs("notifications.outbox", level="ERROR"),
        ):
            with self.assertRaises(DatabaseError):
                relay_outbox_batch(
                    worker_id="crashed-worker",
                    publisher=publisher,
                    producer=Mock(),
                )
        publisher.assert_called_once()
        self.outbox.refresh_from_db()
        self.assertEqual(self.outbox.status, OutboxEvent.Status.PROCESSING)
        self.assertEqual(self.outbox.locked_by, "crashed-worker")

    def test_stale_processing_recovery_requeues_or_fails(self):
        now = timezone.now()
        self.outbox.status = OutboxEvent.Status.PROCESSING
        self.outbox.attempts = 1
        self.outbox.locked_at = now - timedelta(seconds=120)
        self.outbox.locked_by = "dead-worker"
        self.outbox.save()

        exhausted_notification = Notification.objects.create(
            tenant=self.tenant,
            recipient="exhausted@example.test",
            subject="Subject",
            message="Body",
            idempotency_key=f"exhausted-{uuid.uuid4()}",
            request_hash="1" * 64,
        )
        exhausted = build_notification_outbox_event(exhausted_notification)
        exhausted.status = OutboxEvent.Status.PROCESSING
        exhausted.attempts = 5
        exhausted.locked_at = now - timedelta(seconds=120)
        exhausted.locked_by = "dead-worker"
        exhausted.save()

        fresh_notification = Notification.objects.create(
            tenant=self.tenant,
            recipient="fresh@example.test",
            subject="Subject",
            message="Body",
            idempotency_key=f"fresh-{uuid.uuid4()}",
            request_hash="2" * 64,
        )
        fresh = build_notification_outbox_event(fresh_notification)
        fresh.status = OutboxEvent.Status.PROCESSING
        fresh.attempts = 1
        fresh.locked_at = now - timedelta(seconds=10)
        fresh.locked_by = "live-worker"
        fresh.save()

        with self.assertLogs("notifications.outbox", level="WARNING"):
            recovered = recover_stale_processing_events(
                now=now,
                lock_timeout_seconds=60.0,
                max_attempts=5,
                backoff_base_seconds=1.0,
                backoff_jitter_seconds=0.0,
            )

        self.assertEqual(recovered, 2)
        self.outbox.refresh_from_db()
        exhausted.refresh_from_db()
        fresh.refresh_from_db()

        self.assertEqual(self.outbox.status, OutboxEvent.Status.PENDING)
        self.assertIsNone(self.outbox.locked_at)
        self.assertEqual(exhausted.status, OutboxEvent.Status.FAILED)
        self.assertIsNone(exhausted.locked_at)
        self.assertEqual(fresh.status, OutboxEvent.Status.PROCESSING)
        self.assertEqual(fresh.locked_by, "live-worker")

    def test_backoff_calculation_and_error_sanitization(self):
        self.assertEqual(
            calculate_retry_delay_seconds(1, base_seconds=2, max_seconds=10, jitter_seconds=0),
            2,
        )
        self.assertEqual(
            calculate_retry_delay_seconds(2, base_seconds=2, max_seconds=10, jitter_seconds=0),
            4,
        )
        self.assertEqual(
            calculate_retry_delay_seconds(5, base_seconds=2, max_seconds=10, jitter_seconds=0),
            10,
        )
        jittered = calculate_retry_delay_seconds(1, base_seconds=2, max_seconds=10, jitter_seconds=0.5)
        self.assertGreaterEqual(jittered, 2.0)
        self.assertLessEqual(jittered, 2.5)

        sanitized = sanitize_error_message(
            RuntimeError("auth password=supersecret token:abc ef_1234567890_xyz\tline"),
            max_length=200,
        )
        self.assertNotIn("supersecret", sanitized)
        self.assertNotIn("ef_1234567890_xyz", sanitized)
        self.assertNotIn("\t", sanitized)

    def test_management_commands_inspect_retry_and_relay_once(self):
        stdout = StringIO()
        call_command("manage_outbox", "--status", "pending", stdout=stdout)
        data = json.loads(stdout.getvalue())
        self.assertEqual(data["counts"]["pending"], 1)
        self.assertEqual(len(data["events"]), 1)
        self.assertNotIn("recipient", data["events"][0])
        self.assertNotIn("message", data["events"][0])

        self.outbox.status = OutboxEvent.Status.FAILED
        self.outbox.attempts = 5
        self.outbox.last_error = "Temporary error"
        self.outbox.save()

        retry_out = StringIO()
        call_command("manage_outbox", "--retry-id", str(self.outbox.id), stdout=retry_out)
        self.assertIn("Requeued failed outbox event", retry_out.getvalue())

        with self.assertRaises(CommandError):
            call_command("manage_outbox", "--retry-id", "not-a-uuid")

        relay_out = StringIO()
        with patch("notifications.outbox.create_producer", return_value=Mock()), patch(
            "notifications.outbox.publish_notification_event"
        ) as mock_publish:
            call_command("relay_outbox", "--once", stdout=relay_out)

        mock_publish.assert_called_once()
        self.assertIn("published=1", relay_out.getvalue())
        self.outbox.refresh_from_db()
        self.assertEqual(self.outbox.status, OutboxEvent.Status.PUBLISHED)


class OutboxConcurrencyTests(TransactionTestCase):
    def test_concurrent_workers_claim_disjoint_pending_events(self):
        tenant = Tenant.objects.create(name="Concurrent Tenant")
        created_ids = []
        for index in range(6):
            notification = Notification.objects.create(
                tenant=tenant,
                recipient=f"user{index}@example.test",
                subject="Concurrent",
                message="Body",
                idempotency_key=f"concurrent-{index}",
                request_hash=f"{index:064d}",
            )
            event = build_notification_outbox_event(notification)
            event.save()
            created_ids.append(event.id)

        barrier = Barrier(2)
        results = {}
        errors = []

        def worker(worker_id):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                claimed = claim_pending_events(batch_size=3, worker_id=worker_id)
                results[worker_id] = [event.id for event in claimed]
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
        claimed_a = set(results["worker-a"])
        claimed_b = set(results["worker-b"])
        self.assertTrue(claimed_a.isdisjoint(claimed_b))
        self.assertEqual(claimed_a | claimed_b, set(created_ids))
        self.assertEqual(
            OutboxEvent.objects.filter(status=OutboxEvent.Status.PROCESSING).count(),
            6,
        )
