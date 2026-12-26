import uuid
from datetime import datetime, timezone
from threading import Event
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings
from kafka.errors import KafkaTimeoutError
from kafka.structs import TopicPartition

from messaging.kafka_client import (
    KafkaPublishError,
    consume_events,
    create_consumer,
    create_producer,
    process_consumer_batch,
    publish_notification_event,
)
from messaging.kafka_events import (
    EventValidationError,
    create_notification_created_event,
    deserialize_notification_event,
    serialize_notification_event,
    validate_notification_event,
)


def sample_event():
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": "notification.created",
        "schema_version": 1,
        "occurred_at": "2026-12-26T10:00:00+00:00",
        "tenant_id": str(uuid.uuid4()),
        "notification_id": str(uuid.uuid4()),
        "channel": "email",
    }


class KafkaEventSchemaTests(SimpleTestCase):
    def test_event_serializes_and_deserializes_as_utf8_json(self):
        event = sample_event()
        decoded = deserialize_notification_event(serialize_notification_event(event))
        self.assertEqual(decoded, event)

    def test_builder_uses_notification_and_tenant_ids_without_content(self):
        tenant_id = uuid.uuid4()
        notification_id = uuid.uuid4()
        event = create_notification_created_event(tenant_id, notification_id)
        self.assertEqual(event["tenant_id"], str(tenant_id))
        self.assertEqual(event["notification_id"], str(notification_id))
        self.assertNotIn("recipient", event)
        self.assertNotIn("message", event)
        self.assertNotIn("subject", event)

    def test_rejects_missing_extra_and_unsupported_fields(self):
        event = sample_event()
        with self.assertRaises(EventValidationError):
            validate_notification_event({**event, "message": "sensitive"})
        with self.assertRaises(EventValidationError):
            validate_notification_event({key: value for key, value in event.items() if key != "tenant_id"})
        with self.assertRaises(EventValidationError):
            validate_notification_event({**event, "schema_version": 2})

    def test_rejects_invalid_json_utf8_and_naive_timestamp(self):
        with self.assertRaises(EventValidationError):
            deserialize_notification_event(b"not-json")
        with self.assertRaises(EventValidationError):
            deserialize_notification_event(b"\xff")
        with self.assertRaises(EventValidationError):
            validate_notification_event({**sample_event(), "occurred_at": "2026-12-26T10:00:00"})

    def test_rejects_invalid_identifier_or_event_type(self):
        event = sample_event()
        with self.assertRaises(EventValidationError):
            validate_notification_event({**event, "tenant_id": "not-a-uuid"})
        with self.assertRaises(EventValidationError):
            validate_notification_event({**event, "event_type": "notification.failed"})

    def test_iso_utc_timestamp_is_accepted(self):
        event = create_notification_created_event(
            uuid.uuid4(), uuid.uuid4(), occurred_at=datetime(2026, 12, 26, tzinfo=timezone.utc)
        )
        self.assertTrue(event["occurred_at"].endswith("+00:00"))


class KafkaClientUnitTests(SimpleTestCase):
    @override_settings(
        KAFKA_BOOTSTRAP_SERVERS=["kafka-a:9092", "kafka-b:9092"],
        KAFKA_CLIENT_ID="test-client",
        KAFKA_REQUEST_TIMEOUT_MS=2345,
        KAFKA_BOOTSTRAP_TIMEOUT_MS=678,
    )
    @patch("messaging.kafka_client.KafkaProducer")
    def test_producer_configuration(self, producer_class):
        create_producer()
        options = producer_class.call_args.kwargs
        self.assertEqual(options["bootstrap_servers"], ["kafka-a:9092", "kafka-b:9092"])
        self.assertEqual(options["client_id"], "test-client")
        self.assertEqual(options["acks"], "all")
        self.assertEqual(options["retries"], 5)
        self.assertEqual(options["request_timeout_ms"], 2345)
        self.assertEqual(options["bootstrap_timeout_ms"], 678)

    @override_settings(
        KAFKA_BOOTSTRAP_SERVERS=["kafka:9092"],
        KAFKA_CLIENT_ID="test-client",
        KAFKA_CONSUMER_GROUP="eventflow-test-group",
        KAFKA_REQUEST_TIMEOUT_MS=2345,
        KAFKA_BOOTSTRAP_TIMEOUT_MS=678,
    )
    @patch("messaging.kafka_client.KafkaConsumer")
    def test_consumer_configuration_disables_automatic_commits(self, consumer_class):
        create_consumer()
        options = consumer_class.call_args.kwargs
        self.assertEqual(options["group_id"], "eventflow-test-group")
        self.assertFalse(options["enable_auto_commit"])
        self.assertEqual(options["auto_offset_reset"], "earliest")

    @patch("messaging.kafka_client.create_consumer")
    def test_consumer_closes_on_graceful_shutdown(self, create):
        consumer = Mock()
        create.return_value = consumer
        stop_event = Event()
        stop_event.set()

        consume_events(Mock(), stop_event)

        consumer.close.assert_called_once_with(autocommit=False)

    @patch("messaging.kafka_client.create_producer")
    def test_publish_waits_for_ack_flushes_and_closes_owned_producer(self, create):
        event = sample_event()
        producer = Mock()
        metadata = Mock(topic="notification.events", partition=2, offset=14)
        producer.send.return_value.get.return_value = metadata
        create.return_value = producer

        result = publish_notification_event(event)

        self.assertIs(result, metadata)
        producer.send.assert_called_once()
        self.assertEqual(producer.send.call_args.kwargs["key"], event["tenant_id"])
        producer.send.return_value.get.assert_called_once()
        producer.flush.assert_called_once()
        producer.close.assert_called_once()

    @patch("messaging.kafka_client.create_producer")
    def test_publish_failure_is_raised_and_producer_is_closed(self, create):
        producer = Mock()
        producer.send.return_value.get.side_effect = KafkaTimeoutError("delivery timed out")
        create.return_value = producer

        with self.assertLogs("messaging.kafka_client", level="ERROR"):
            with self.assertRaises(KafkaPublishError):
                publish_notification_event(sample_event())
        producer.close.assert_called_once()

    def test_consumer_handler_is_called_and_offset_is_explicitly_committed(self):
        consumer = Mock()
        record = Mock(
            topic="notification.events",
            partition=1,
            offset=8,
            value=serialize_notification_event(sample_event()),
        )
        handler = Mock()

        count = process_consumer_batch(
            consumer,
            {TopicPartition(record.topic, record.partition): [record]},
            handler,
        )

        self.assertEqual(count, 1)
        handler.assert_called_once_with(deserialize_notification_event(record.value))
        committed = consumer.commit.call_args.kwargs["offsets"]
        self.assertEqual(committed[TopicPartition(record.topic, record.partition)].offset, 9)

    def test_invalid_event_is_logged_and_offset_is_not_committed(self):
        consumer = Mock()
        record = Mock(topic="notification.events", partition=0, offset=3, value=b"invalid-json")
        with self.assertLogs("messaging.kafka_client", level="ERROR"):
            with self.assertRaises(EventValidationError):
                process_consumer_batch(
                    consumer,
                    {TopicPartition(record.topic, record.partition): [record]},
                    Mock(),
                )
        consumer.commit.assert_not_called()

    def test_handler_failure_leaves_offset_uncommitted(self):
        consumer = Mock()
        record = Mock(
            topic="notification.events",
            partition=0,
            offset=3,
            value=serialize_notification_event(sample_event()),
        )
        with self.assertLogs("messaging.kafka_client", level="ERROR"):
            with self.assertRaisesRegex(RuntimeError, "handler failure"):
                process_consumer_batch(
                    consumer,
                    {TopicPartition(record.topic, record.partition): [record]},
                    Mock(side_effect=RuntimeError("handler failure")),
                )
        consumer.commit.assert_not_called()
