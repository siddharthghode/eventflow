import re

from django.contrib.auth.hashers import check_password
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from accounts.models import APIKey

API_KEY_PATTERN = re.compile(r"^ef_([a-f0-9]{16})_")


class ApiKeyAuthentication(BaseAuthentication):
    """Authenticate a tenant-scoped key supplied through X-API-Key."""

    def authenticate(self, request):
        raw_key = request.headers.get("X-API-Key")
        if raw_key is None:
            return None

        match = API_KEY_PATTERN.match(raw_key)
        if not match:
            raise AuthenticationFailed("Invalid API key.")

        api_key = (
            APIKey.objects.select_related("tenant", "created_by")
            .filter(prefix=match.group(1), revoked_at__isnull=True)
            .first()
        )
        if api_key is None or not api_key.created_by.is_active or not check_password(raw_key, api_key.key_hash):
            raise AuthenticationFailed("Invalid API key.")

        return api_key.created_by, api_key

    def authenticate_header(self, request):
        return "X-API-Key"
