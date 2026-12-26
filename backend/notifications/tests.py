import time
from unittest.mock import patch

import redis
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import APIKey
from notifications.cache import (
    build_notification_summary,
    get_notification_summary,
    invalidate_notification_summary,
    notification_summary_cache_key,
)
from notifications.models import Notification
from notifications.rate_limit import notification_create_rate_key
from tenants.models import Membership, Tenant

User = get_user_model()


class NotificationAPITests(APITestCase):
    password = "A-long-test-password-739!"
    payload = {
        "recipient": "customer@example.test",
        "subject": "Welcome",
        "message": "Your account is ready.",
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
            username="owner", email="owner@example.test", password=self.password
        )
        self.tenant = Tenant.objects.create(name="Tenant One")
        Membership.objects.create(tenant=self.tenant, user=self.owner, role=Membership.Role.OWNER)
        self.other_user = User.objects.create_user(
            username="other", email="other@example.test", password=self.password
        )
        self.other_tenant = Tenant.objects.create(name="Tenant Two")
        Membership.objects.create(
            tenant=self.other_tenant, user=self.other_user, role=Membership.Role.OWNER
        )

    def access_token(self, user):
        response = self.client.post(
            "/api/auth/token/",
            {"username": user.username, "password": self.password},
            format="json",
        )
        return response.data["access"]

    def make_api_key(self, tenant, user):
        raw_key = f"ef_{'a' * 16}_{'b' * 43}"
        api_key = APIKey.objects.create(
            tenant=tenant,
            created_by=user,
            name="test key",
            prefix="a" * 16,
            key_hash="",
        )
        from django.contrib.auth.hashers import make_password

        api_key.key_hash = make_password(raw_key)
        api_key.save(update_fields=("key_hash",))
        return raw_key

    def create_notification(self, tenant, user, idempotency_key="request-001", payload=None):
        return self.client.post(
            "/api/notifications/",
            payload or self.payload,
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.access_token(user)}",
            HTTP_X_TENANT_ID=str(tenant.pk),
            HTTP_IDEMPOTENCY_KEY=idempotency_key,
        )

    def test_jwt_notification_creation_and_detail(self):
        created = self.create_notification(self.tenant, self.owner)
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data["status"], Notification.Status.PENDING)

        detail = self.client.get(
            f"/api/notifications/{created.data['id']}/",
            HTTP_AUTHORIZATION=f"Bearer {self.access_token(self.owner)}",
            HTTP_X_TENANT_ID=str(self.tenant.pk),
        )
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data["id"], created.data["id"])

    def test_idempotent_request_returns_existing_notification(self):
        first = self.create_notification(self.tenant, self.owner)
        second = self.create_notification(self.tenant, self.owner)

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data["id"], second.data["id"])
        self.assertEqual(Notification.objects.filter(tenant=self.tenant).count(), 1)

    def test_idempotency_key_cannot_be_reused_for_different_payload(self):
        self.create_notification(self.tenant, self.owner)
        different = {**self.payload, "subject": "Different content"}
        response = self.create_notification(self.tenant, self.owner, payload=different)

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Notification.objects.filter(tenant=self.tenant).count(), 1)

    def test_same_idempotency_key_can_be_used_by_different_tenants(self):
        first = self.create_notification(self.tenant, self.owner, idempotency_key="shared-key")
        second = self.create_notification(
            self.other_tenant, self.other_user, idempotency_key="shared-key"
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(first.data["id"], second.data["id"])

    def test_idempotency_header_is_required(self):
        response = self.client.post(
            "/api/notifications/",
            self.payload,
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {self.access_token(self.owner)}",
            HTTP_X_TENANT_ID=str(self.tenant.pk),
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_api_key_authenticates_notification_request(self):
        raw_key = self.make_api_key(self.tenant, self.owner)
        response = self.client.post(
            "/api/notifications/",
            self.payload,
            format="json",
            HTTP_X_API_KEY=raw_key,
            HTTP_IDEMPOTENCY_KEY="api-key-request",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Notification.objects.get(pk=response.data["id"]).tenant, self.tenant)

    def test_invalid_api_key_and_missing_credentials_are_rejected(self):
        invalid = self.client.get("/api/notifications/", HTTP_X_API_KEY="ef_invalid")
        anonymous = self.client.get("/api/notifications/")
        self.assertEqual(invalid.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(anonymous.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_api_key_is_bound_to_its_tenant(self):
        raw_key = self.make_api_key(self.tenant, self.owner)
        response = self.client.get(
            "/api/notifications/",
            HTTP_X_API_KEY=raw_key,
            HTTP_X_TENANT_ID=str(self.other_tenant.pk),
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_user_cannot_read_another_tenants_notification(self):
        notification = self.create_notification(self.other_tenant, self.other_user)
        response = self.client.get(
            f"/api/notifications/{notification.data['id']}/",
            HTTP_AUTHORIZATION=f"Bearer {self.access_token(self.owner)}",
            HTTP_X_TENANT_ID=str(self.other_tenant.pk),
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_notification_listing_is_tenant_scoped(self):
        self.create_notification(self.tenant, self.owner)
        self.create_notification(self.other_tenant, self.other_user)
        response = self.client.get(
            "/api/notifications/",
            HTTP_AUTHORIZATION=f"Bearer {self.access_token(self.owner)}",
            HTTP_X_TENANT_ID=str(self.tenant.pk),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["recipient"], self.payload["recipient"])

    def test_jwt_requires_a_tenant_header(self):
        response = self.client.get(
            "/api/notifications/", HTTP_AUTHORIZATION=f"Bearer {self.access_token(self.owner)}"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_health_endpoint_checks_database(self):
        with patch("config.urls.get_redis_client") as get_redis_client:
            get_redis_client.return_value.ping.return_value = True
            response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok", "redis": "ok"})

    def test_health_endpoint_reports_redis_failure(self):
        with patch("config.urls.get_redis_client") as get_redis_client:
            get_redis_client.return_value.ping.side_effect = redis.ConnectionError("offline")
            response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json(), {"status": "unavailable", "database": "ok", "redis": "unavailable"})

    def test_openapi_schema_is_available(self):
        response = self.client.get("/api/schema/", HTTP_ACCEPT="application/vnd.oai.openapi+json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        schema = response.json()
        self.assertIn("/api/notifications/", schema["paths"])
        self.assertEqual(
            schema["components"]["securitySchemes"]["ApiKeyAuth"],
            {"type": "apiKey", "in": "header", "name": "X-API-Key"},
        )
        key_path = "/api/tenants/{tenant_id}/api-keys/"
        self.assertEqual(schema["paths"][key_path]["post"]["security"], [{"jwtAuth": []}])
        self.assertEqual(self.client.get("/api/docs/").status_code, status.HTTP_200_OK)

    def test_summary_is_cached_and_tenant_scoped(self):
        self.create_notification(self.tenant, self.owner)
        own = self.client.get(
            "/api/notifications/summary/",
            HTTP_AUTHORIZATION=f"Bearer {self.access_token(self.owner)}",
            HTTP_X_TENANT_ID=str(self.tenant.pk),
        )
        other = self.client.get(
            "/api/notifications/summary/",
            HTTP_AUTHORIZATION=f"Bearer {self.access_token(self.other_user)}",
            HTTP_X_TENANT_ID=str(self.other_tenant.pk),
        )
        self.assertEqual(own.data, {"total": 1, "pending": 1, "processing": 0, "delivered": 0, "failed": 0})
        self.assertEqual(other.data["total"], 0)
        self.assertEqual(cache.get(notification_summary_cache_key(self.tenant.pk)), own.data)
        self.assertEqual(cache.get(notification_summary_cache_key(self.other_tenant.pk)), other.data)

    def test_summary_cache_hit_skips_second_aggregate_query(self):
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as first_queries:
            first = get_notification_summary(self.tenant.pk)
        with CaptureQueriesContext(connection) as second_queries:
            second = get_notification_summary(self.tenant.pk)
        self.assertEqual(first, second)
        self.assertEqual(len(first_queries), 1)
        self.assertEqual(len(second_queries), 0)

    @override_settings(NOTIFICATION_SUMMARY_CACHE_TTL=1)
    def test_summary_cache_expires(self):
        get_notification_summary(self.tenant.pk)
        time.sleep(1.05)
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as queries:
            get_notification_summary(self.tenant.pk)
        self.assertEqual(len(queries), 1)

    def test_created_notification_invalidates_summary(self):
        get_notification_summary(self.tenant.pk)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.create_notification(self.tenant, self.owner)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(cache.get(notification_summary_cache_key(self.tenant.pk)))

    def test_updated_notification_invalidates_summary_after_commit(self):
        response = self.create_notification(self.tenant, self.owner)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        key = notification_summary_cache_key(self.tenant.pk)
        get_notification_summary(self.tenant.pk)
        self.assertIsNotNone(cache.get(key))
        with self.captureOnCommitCallbacks(execute=True):
            notification = Notification.objects.get(pk=response.data["id"])
            notification.status = Notification.Status.DELIVERED
            notification.save(update_fields=("status",))
        self.assertIsNone(cache.get(key))

    def test_cache_read_failure_falls_back_to_postgres(self):
        with (
            patch("notifications.cache.cache.get", side_effect=redis.TimeoutError("timed out")),
            self.assertLogs("notifications.cache", level="WARNING"),
        ):
            self.assertEqual(build_notification_summary(self.tenant.pk), get_notification_summary(self.tenant.pk))

    def test_cache_write_failure_still_returns_database_counts(self):
        with (
            patch("notifications.cache.cache.set", side_effect=redis.ConnectionError("offline")),
            self.assertLogs("notifications.cache", level="WARNING"),
        ):
            self.assertEqual(build_notification_summary(self.tenant.pk), get_notification_summary(self.tenant.pk))

    def test_cache_invalidation_failure_does_not_undo_notification(self):
        key = notification_summary_cache_key(self.tenant.pk)
        cache.set(key, {"total": 0}, timeout=30)
        with (
            patch("notifications.cache.cache.delete", side_effect=redis.ConnectionError("offline")),
            self.assertLogs("notifications.cache", level="ERROR"),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.create_notification(self.tenant, self.owner)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Notification.objects.filter(tenant=self.tenant).count(), 1)

    def test_rate_limit_returns_429_with_retry_information(self):
        with patch(
            "notifications.views.consume_notification_create_token",
            return_value={"allowed": False, "limit": 2, "remaining": 0, "retry_after": 17},
        ):
            response = self.create_notification(self.tenant, self.owner)
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(response["Retry-After"], "17")
        self.assertEqual(response["X-RateLimit-Limit"], "2")
        self.assertEqual(Notification.objects.count(), 0)

    def test_redis_unavailable_fails_closed_with_503(self):
        with (
            patch(
                "notifications.views.consume_notification_create_token",
                side_effect=redis.ConnectionError("offline"),
            ),
            self.assertLogs("notifications.views", level="ERROR"),
        ):
            response = self.create_notification(self.tenant, self.owner)
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response["Retry-After"], "1")
        self.assertEqual(Notification.objects.count(), 0)

    def test_redis_connection_timeout_fails_closed_with_503(self):
        with (
            patch(
                "notifications.views.consume_notification_create_token",
                side_effect=redis.TimeoutError("timed out"),
            ),
            self.assertLogs("notifications.views", level="ERROR"),
        ):
            response = self.create_notification(self.tenant, self.owner)
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(Notification.objects.count(), 0)

    def test_rate_limit_keys_are_independent_per_tenant(self):
        self.assertNotEqual(
            notification_create_rate_key(self.tenant.pk),
            notification_create_rate_key(self.other_tenant.pk),
        )
