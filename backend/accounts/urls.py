from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from accounts.views import APIKeyListCreateView, APIKeyRevokeView, LogoutView, RegistrationView

urlpatterns = [
    path("auth/register/", RegistrationView.as_view(), name="register"),
    path("auth/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("tenants/<uuid:tenant_id>/api-keys/", APIKeyListCreateView.as_view(), name="api-key-list-create"),
    path("tenants/<uuid:tenant_id>/api-keys/<uuid:key_id>/", APIKeyRevokeView.as_view(), name="api-key-revoke"),
]
