import logging

from django.conf import settings
from kafka import KafkaConsumer, KafkaProducer
from kafka.errors import KafkaError
from kafka.structs import OffsetAndMetadata, TopicPartition

from messaging.kafka_events import deserialize_notification_event, serialize_notification_event

logger = logging.getLogger(__name__)


class KafkaPublishError(RuntimeError):
    """Raised when Kafka does not acknowledge an event publish."""


def _kafka_security_kwargs():
    """Return optional TLS/SASL keyword args (defaults to PLAINTEXT for local dev/Kind)."""
    protocol = getattr(settings, "KAFKA_SECURITY_PROTOCOL", "PLAINTEXT")
    if protocol == "PLAINTEXT":
        return {}
    kwargs = {"security_protocol": protocol}
    mechanism = getattr(settings, "KAFKA_SASL_MECHANISM", "")
    if mechanism:
        kwargs["sasl_mechanism"] = mechanism
    if mechanism == "OAUTHBEARER":
        raise RuntimeError(
            "KAFKA_SASL_MECHANISM=OAUTHBEARER (Amazon MSK IAM auth) requires installing "
            "aws-msk-iam-sasl-signer-python and attaching a token provider. "
            "See docs/aws-deployment.md."
        )
    return kwargs


def create_producer():
    return KafkaProducer(
        bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
        client_id=settings.KAFKA_CLIENT_ID,
        key_serializer=lambda key: key.encode("utf-8"),
        value_serializer=serialize_notification_event,
        acks="all",
        retries=5,
        request_timeout_ms=settings.KAFKA_REQUEST_TIMEOUT_MS,
        max_block_ms=settings.KAFKA_REQUEST_TIMEOUT_MS,
        bootstrap_timeout_ms=settings.KAFKA_BOOTSTRAP_TIMEOUT_MS,
        **_kafka_security_kwargs(),
    )


def publish_notification_event(event, *, topic=None, producer=None, headers=None):
    event = deserialize_notification_event(serialize_notification_event(event))
    target_topic = topic or settings.KAFKA_NOTIFICATION_TOPIC
    owned = producer is None
    client = producer
    try:
        if client is None:
            client = create_producer()
        send_kwargs = {
            "key": event["tenant_id"],
            "value": event,
        }
        if headers:
            send_kwargs["headers"] = headers
        metadata = client.send(target_topic, **send_kwargs).get(
            timeout=settings.KAFKA_DELIVERY_TIMEOUT_SECONDS
        )
        client.flush(timeout=settings.KAFKA_DELIVERY_TIMEOUT_SECONDS)
        logger.info(
            "Published notification event",
            extra={
                "event_id": event["event_id"],
                "tenant_id": event["tenant_id"],
                "notification_id": event["notification_id"],
                "kafka_topic": metadata.topic,
                "kafka_partition": metadata.partition,
                "kafka_offset": metadata.offset,
            },
        )
        return metadata
    except (KafkaError, OSError, TimeoutError) as error:
        logger.exception(
            "Kafka notification event publish failed",
            extra={
                "event_id": event["event_id"],
                "tenant_id": event["tenant_id"],
                "notification_id": event["notification_id"],
                "kafka_topic": target_topic,
            },
        )
        raise KafkaPublishError(f"Could not publish event {event['event_id']} to Kafka.") from error
    finally:
        if owned and client is not None:
            try:
                client.close(timeout=settings.KAFKA_DELIVERY_TIMEOUT_SECONDS)
            except (KafkaError, OSError, TimeoutError):
                logger.exception("Kafka producer shutdown failed", extra={"kafka_topic": target_topic})


def create_consumer(*, topic=None, group_id=None):
    return KafkaConsumer(
        topic or settings.KAFKA_NOTIFICATION_TOPIC,
        bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
        client_id=f"{settings.KAFKA_CLIENT_ID}-consumer",
        group_id=group_id or settings.KAFKA_CONSUMER_GROUP,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
        request_timeout_ms=settings.KAFKA_REQUEST_TIMEOUT_MS,
        bootstrap_timeout_ms=settings.KAFKA_BOOTSTRAP_TIMEOUT_MS,
        max_poll_records=10,
        **_kafka_security_kwargs(),
    )


def process_consumer_batch(consumer, records_by_partition, handler):
    processed = 0
    for records in records_by_partition.values():
        for record in records:
            try:
                event = deserialize_notification_event(record.value)
                handler(event)
            except Exception:
                logger.exception(
                    "Kafka event processing failed; offset left uncommitted",
                    extra={
                        "kafka_topic": record.topic,
                        "kafka_partition": record.partition,
                        "kafka_offset": record.offset,
                    },
                )
                raise

            consumer.commit(
                offsets={
                    TopicPartition(record.topic, record.partition): OffsetAndMetadata(
                        record.offset + 1, ""
                    )
                }
            )
            logger.info(
                "Processed notification event",
                extra={
                    "event_id": event["event_id"],
                    "tenant_id": event["tenant_id"],
                    "notification_id": event["notification_id"],
                    "kafka_topic": record.topic,
                    "kafka_partition": record.partition,
                    "kafka_offset": record.offset,
                },
            )
            processed += 1
    return processed


def consume_events(handler, stop_event, *, topic=None, group_id=None):
    consumer = create_consumer(topic=topic, group_id=group_id)
    try:
        while not stop_event.is_set():
            records = consumer.poll(timeout_ms=settings.KAFKA_CONSUMER_POLL_TIMEOUT_MS)
            if records:
                process_consumer_batch(consumer, records, handler)
    except (KafkaError, OSError):
        logger.exception("Kafka consumer failed")
        raise
    finally:
        consumer.close(autocommit=False)
