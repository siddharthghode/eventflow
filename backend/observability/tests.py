import json
import logging
import os
import tempfile
import unittest
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from prometheus_client import Counter, REGISTRY

from observability.context import bind_observability_context
from observability.logging import StructuredJsonFormatter
from observability.metrics import (
    NOTIFICATIONS_CREATED_TOTAL,
    classify_sql_operation,
    ensure_prometheus_multiproc_dir,
    render_prometheus_metrics,
)
from observability.tracing import (
    context_from_traceparent,
    extract_kafka_trace_headers,
    get_current_traceparent,
    get_tracer,
    inject_trace_headers,
    to_kafka_headers,
)


class ObservabilityTests(SimpleTestCase):
    def test_sql_operation_classifier(self):
        self.assertEqual(classify_sql_operation("SELECT * FROM foo"), "SELECT")
        self.assertEqual(classify_sql_operation("  insert into bar values (1)"), "INSERT")
        self.assertEqual(classify_sql_operation("UPDATE baz SET x=1"), "UPDATE")
        self.assertEqual(classify_sql_operation("DELETE FROM qux"), "DELETE")
        self.assertEqual(classify_sql_operation("BEGIN"), "OTHER")
        self.assertEqual(classify_sql_operation(""), "OTHER")

    def test_metrics_endpoint_exposes_expected_metrics_without_high_cardinality_labels(self):
        NOTIFICATIONS_CREATED_TOTAL.labels(outcome="created").inc()
        response = self.client.get("/metrics")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response["Content-Type"])
        body = response.content.decode("utf-8")
        self.assertIn("eventflow_http_requests_total", body)
        self.assertIn("eventflow_http_request_duration_seconds", body)
        self.assertIn("eventflow_notifications_created_total", body)
        for forbidden in ("tenant_id=", "recipient=", "email=", "api_key=", "notification_id="):
            self.assertNotIn(forbidden, body)

    def test_metrics_endpoint_blocks_proxied_requests_without_token(self):
        response = self.client.get("/metrics", HTTP_X_FORWARDED_FOR="203.0.113.10")
        self.assertEqual(response.status_code, 403)

    @override_settings(METRICS_AUTH_TOKEN="test-scrape-token")
    def test_metrics_endpoint_enforces_bearer_token_when_configured(self):
        self.assertEqual(self.client.get("/metrics").status_code, 403)
        self.assertEqual(
            self.client.get("/metrics", HTTP_AUTHORIZATION="Bearer wrong-token").status_code,
            403,
        )
        ok = self.client.get("/metrics", HTTP_AUTHORIZATION="Bearer test-scrape-token")
        self.assertEqual(ok.status_code, 200)

    def test_correlation_id_propagated_and_sanitized(self):
        resp = self.client.get("/metrics", HTTP_X_CORRELATION_ID="corr-123_abc.42")
        self.assertEqual(resp["X-Correlation-ID"], "corr-123_abc.42")

        sanitized = self.client.get("/metrics", HTTP_X_CORRELATION_ID="bad\nheader with spaces")
        self.assertNotEqual(sanitized["X-Correlation-ID"], "bad\nheader with spaces")
        self.assertTrue(len(sanitized["X-Correlation-ID"]) >= 16)

    def test_structured_json_formatter_includes_context_and_redacts_secrets(self):
        formatter = StructuredJsonFormatter(service_name="eventflow-test")
        record = logging.LogRecord(
            name="eventflow.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="User token=supersecret api_key=ef_1234567890abcdef_xyz Bearer jwt.abc.def",
            args=(),
            exc_info=None,
        )
        record.password = "hunter2"
        record.recipient = "secret@example.test"
        with bind_observability_context(
            correlation_id="corr-xyz",
            event_id="evt-111",
            notification_id="ntf-222",
        ):
            line = formatter.format(record)

        parsed = json.loads(line)
        self.assertEqual(parsed["service"], "eventflow-test")
        self.assertEqual(parsed["correlation_id"], "corr-xyz")
        self.assertEqual(parsed["event_id"], "evt-111")
        self.assertEqual(parsed["notification_id"], "ntf-222")
        self.assertEqual(parsed["password"], "[REDACTED]")
        self.assertEqual(parsed["recipient"], "[REDACTED]")
        self.assertNotIn("supersecret", parsed["message"])
        self.assertNotIn("ef_1234567890abcdef_xyz", parsed["message"])
        self.assertNotIn("jwt.abc.def", parsed["message"])

    def test_trace_context_round_trip_through_outbox_and_kafka_headers(self):
        tracer = get_tracer("eventflow.test")
        with tracer.start_as_current_span("api.request") as parent_span:
            parent_trace_id = parent_span.get_span_context().trace_id
            traceparent = get_current_traceparent()
            self.assertTrue(traceparent.startswith("00-"))

        # Simulate outbox relay loading traceparent from PostgreSQL and injecting into Kafka headers
        relay_ctx = context_from_traceparent(traceparent)
        with tracer.start_as_current_span("outbox.publish", context=relay_ctx) as relay_span:
            self.assertEqual(relay_span.get_span_context().trace_id, parent_trace_id)
            kafka_headers = to_kafka_headers(inject_trace_headers({"x-correlation-id": "corr-77"}))

        # Simulate notification worker extracting headers from Kafka record
        extracted = extract_kafka_trace_headers(kafka_headers)
        self.assertEqual(extracted["x-correlation-id"], "corr-77")
        self.assertIn("traceparent", extracted)
        worker_ctx = context_from_traceparent(extracted["traceparent"])
        with tracer.start_as_current_span("worker.consume", context=worker_ctx) as worker_span:
            self.assertEqual(worker_span.get_span_context().trace_id, parent_trace_id)

    def test_render_prometheus_metrics_multiprocess_fallback(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {"PROMETHEUS_MULTIPROC_DIR": tmpdir}):
                # Empty directory still renders cleanly via MultiProcessCollector.
                data = render_prometheus_metrics()
                self.assertIsInstance(data, bytes)

    def test_ensure_prometheus_multiproc_dir_creates_missing_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_dir = os.path.join(tmpdir, "nested", "prometheus_multiproc")
            self.assertFalse(os.path.exists(missing_dir))
            with patch.dict(os.environ, {"PROMETHEUS_MULTIPROC_DIR": missing_dir}):
                result = ensure_prometheus_multiproc_dir()
                self.assertEqual(result, missing_dir)
                self.assertTrue(os.path.isdir(missing_dir))
                # Calling again on an existing directory succeeds safely.
                self.assertEqual(ensure_prometheus_multiproc_dir(), missing_dir)
                # Rendering against the newly created directory succeeds cleanly.
                self.assertIsInstance(render_prometheus_metrics(), bytes)

    def test_ensure_prometheus_multiproc_dir_noop_when_unset_or_blank(self):
        with patch.dict(os.environ, {"PROMETHEUS_MULTIPROC_DIR": "   "}):
            self.assertEqual(ensure_prometheus_multiproc_dir(), "")
        env_without = {k: v for k, v in os.environ.items() if k != "PROMETHEUS_MULTIPROC_DIR"}
        with patch.dict(os.environ, env_without, clear=True):
            self.assertEqual(ensure_prometheus_multiproc_dir(), "")
