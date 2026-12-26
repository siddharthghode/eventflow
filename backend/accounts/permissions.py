from rest_framework.permissions import BasePermission

from accounts.models import APIKey


class JWTOnly(BasePermission):
    """Prevent tenant administration endpoints from accepting API keys."""

    message = "Use a JWT access token for this endpoint."

    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated and not isinstance(request.auth, APIKey)
