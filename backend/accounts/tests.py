from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework.throttling import ScopedRateThrottle

from accounts.models import APIKey
from tenants.models import Membership

User = get_user_model()


class AccountAndAuthenticationTests(APITestCase):
    password = "A-long-test-password-739!"

    def setUp(self):
        self.user = User.objects.create_user(
            username="alice",
            email="alice@example.test",
            password=self.password,
        )
        self.tenant_response = self.client.post(
            "/api/tenants/",
            {"name": "Acme"},
            format="json",
            HTTP_AUTHORIZATION=self.jwt_header(),
        )
        self.tenant_id = self.tenant_response.data["id"]

    def jwt_header(self):
        response = self.client.post(
            "/api/auth/token/",
            {"username": "alice", "password": self.password},
            format="json",
        )
        return f"Bearer {response.data['access']}"

    def create_api_key(self):
        response = self.client.post(
            f"/api/tenants/{self.tenant_id}/api-keys/",
            {"name": "test key"},
            format="json",
            HTTP_AUTHORIZATION=self.jwt_header(),
        )
        return response

    def test_user_registration_hashes_password_and_does_not_return_it(self):
        response = self.client.post(
            "/api/auth/register/",
            {
                "username": "new-user",
                "email": "NEW@example.test",
                "password": self.password,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(username="new-user")
        self.assertTrue(user.check_password(self.password))
        self.assertEqual(user.email, "new@example.test")
        self.assertNotIn("password", response.data)

    def test_jwt_login_refresh_and_logout(self):
        login = self.client.post(
            "/api/auth/token/",
            {"username": "alice", "password": self.password},
            format="json",
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertIn("access", login.data)
        self.assertIn("refresh", login.data)

        refresh = self.client.post(
            "/api/auth/token/refresh/", {"refresh": login.data["refresh"]}, format="json"
        )
        self.assertEqual(refresh.status_code, status.HTTP_200_OK)
        self.assertIn("access", refresh.data)

        logout = self.client.post(
            "/api/auth/logout/",
            {"refresh": refresh.data["refresh"]},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {refresh.data['access']}",
        )
        self.assertEqual(logout.status_code, status.HTTP_204_NO_CONTENT)

        blacklisted = self.client.post(
            "/api/auth/token/refresh/", {"refresh": refresh.data["refresh"]}, format="json"
        )
        self.assertEqual(blacklisted.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_login_is_rejected(self):
        response = self.client.post(
            "/api/auth/token/",
            {"username": "alice", "password": "wrong-password"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_api_key_is_returned_once_and_only_its_hash_is_stored(self):
        response = self.create_api_key()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        raw_key = response.data["key"]
        api_key = APIKey.objects.get(pk=response.data["id"])

        self.assertNotEqual(api_key.key_hash, raw_key)
        self.assertTrue(check_password(raw_key, api_key.key_hash))
        self.assertNotIn("key", self.client.get(
            f"/api/tenants/{self.tenant_id}/api-keys/",
            HTTP_AUTHORIZATION=self.jwt_header(),
        ).data[0])

    def test_revoked_api_key_can_no_longer_authenticate(self):
        response = self.create_api_key()
        raw_key = response.data["key"]
        revoke = self.client.delete(
            f"/api/tenants/{self.tenant_id}/api-keys/{response.data['id']}/",
            HTTP_AUTHORIZATION=self.jwt_header(),
        )
        self.assertEqual(revoke.status_code, status.HTTP_204_NO_CONTENT)

        request = self.client.get("/api/notifications/", HTTP_X_API_KEY=raw_key)
        self.assertEqual(request.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_api_key_cannot_manage_tenants(self):
        response = self.create_api_key()
        result = self.client.post("/api/tenants/", {"name": "Nope"}, format="json", HTTP_X_API_KEY=response.data["key"])
        self.assertEqual(result.status_code, status.HTTP_403_FORBIDDEN)

    def test_tenant_creation_adds_owner_membership_and_list_is_scoped(self):
        self.assertEqual(self.tenant_response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            Membership.objects.filter(
                tenant_id=self.tenant_id, user=self.user, role=Membership.Role.OWNER
            ).exists()
        )
        listed = self.client.get("/api/tenants/", HTTP_AUTHORIZATION=self.jwt_header())
        self.assertEqual([item["id"] for item in listed.data], [self.tenant_id])

    def test_non_member_cannot_list_or_revoke_another_tenants_api_key(self):
        response = self.create_api_key()
        intruder = User.objects.create_user(username="intruder", password=self.password)
        login = self.client.post(
            "/api/auth/token/", {"username": intruder.username, "password": self.password}, format="json"
        )
        headers = {"HTTP_AUTHORIZATION": f"Bearer {login.data['access']}"}
        keys = self.client.get(f"/api/tenants/{self.tenant_id}/api-keys/", **headers)
        revoke = self.client.delete(
            f"/api/tenants/{self.tenant_id}/api-keys/{response.data['id']}/", **headers
        )
        self.assertEqual(keys.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(revoke.status_code, status.HTTP_404_NOT_FOUND)

    def test_auth_token_endpoint_is_throttled(self):
        cache.clear()
        with patch.dict(ScopedRateThrottle.THROTTLE_RATES, {"auth_token": "2/min"}):
            r1 = self.client.post("/api/auth/token/", {"username": "alice", "password": "wrong"}, format="json")
            r2 = self.client.post("/api/auth/token/", {"username": "alice", "password": "wrong"}, format="json")
            r3 = self.client.post("/api/auth/token/", {"username": "alice", "password": "wrong"}, format="json")
        cache.clear()
        self.assertEqual(r1.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(r2.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(r3.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_livez_endpoint_returns_ok_without_auth(self):
        response = self.client.get("/api/livez/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"status": "ok"})
