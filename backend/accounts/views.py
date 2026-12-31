import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from drf_spectacular.utils import extend_schema

from accounts.models import APIKey
from accounts.permissions import JWTOnly
from accounts.serializers import (
    APIKeyCreateSerializer,
    APIKeyIssuedSerializer,
    APIKeyMetadataSerializer,
    LogoutSerializer,
    RegistrationSerializer,
)
from tenants.models import Tenant


@extend_schema(auth=[])
class RegistrationView(generics.CreateAPIView):
    queryset = get_user_model().objects.all()
    serializer_class = RegistrationSerializer
    permission_classes = (AllowAny,)
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "auth_register"


class ThrottledTokenObtainPairView(TokenObtainPairView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "auth_token"


class ThrottledTokenRefreshView(TokenRefreshView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "auth_token_refresh"


@extend_schema(auth=[{"jwtAuth": []}])
class LogoutView(APIView):
    permission_classes = (IsAuthenticated, JWTOnly)

    @extend_schema(request=LogoutSerializer, responses={204: None, 400: None})
    def post(self, request):
        raw_refresh = request.data.get("refresh")
        if not isinstance(raw_refresh, str) or not raw_refresh:
            return Response({"refresh": "A refresh token is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            token = RefreshToken(raw_refresh)
            if str(token.get("user_id")) != str(request.user.pk):
                raise PermissionDenied("This refresh token belongs to another user.")
            token.blacklist()
        except TokenError:
            return Response({"refresh": "Invalid or expired refresh token."}, status=status.HTTP_400_BAD_REQUEST)

        return Response(status=status.HTTP_204_NO_CONTENT)


def get_member_tenant(request, tenant_id):
    return get_object_or_404(Tenant.objects.filter(memberships__user=request.user), pk=tenant_id)


@extend_schema(auth=[{"jwtAuth": []}])
class APIKeyListCreateView(APIView):
    permission_classes = (IsAuthenticated, JWTOnly)

    @extend_schema(responses=APIKeyMetadataSerializer(many=True))
    def get(self, request, tenant_id):
        tenant = get_member_tenant(request, tenant_id)
        keys = APIKey.objects.filter(tenant=tenant)
        return Response(APIKeyMetadataSerializer(keys, many=True).data)

    @extend_schema(request=APIKeyCreateSerializer, responses={201: APIKeyIssuedSerializer})
    def post(self, request, tenant_id):
        tenant = get_member_tenant(request, tenant_id)
        serializer = APIKeyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        prefix = secrets.token_hex(8)
        raw_key = f"ef_{prefix}_{secrets.token_urlsafe(32)}"
        with transaction.atomic():
            api_key = APIKey.objects.create(
                tenant=tenant,
                created_by=request.user,
                name=serializer.validated_data["name"],
                prefix=prefix,
                key_hash=make_password(raw_key),
            )

        data = APIKeyIssuedSerializer(api_key).data
        data["key"] = raw_key
        return Response(data, status=status.HTTP_201_CREATED)


@extend_schema(auth=[{"jwtAuth": []}])
class APIKeyRevokeView(APIView):
    permission_classes = (IsAuthenticated, JWTOnly)

    @extend_schema(responses={204: None})
    def delete(self, request, tenant_id, key_id):
        tenant = get_member_tenant(request, tenant_id)
        api_key = get_object_or_404(APIKey, pk=key_id, tenant=tenant)
        if api_key.revoked_at is None:
            api_key.revoked_at = timezone.now()
            api_key.save(update_fields=("revoked_at",))
        return Response(status=status.HTTP_204_NO_CONTENT)
