from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import APIKey
from notifications.models import Notification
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
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok"})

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
