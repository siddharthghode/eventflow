from django.urls import path

from accounts.views import (
    APIKeyListCreateView,
    APIKeyRevokeView,
    LogoutView,
    RegistrationView,
    ThrottledTokenObtainPairView,
    ThrottledTokenRefreshView,
)

urlpatterns = [
    path("auth/register/", RegistrationView.as_view(), name="register"),
    path("auth/token/", ThrottledTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("auth/token/refresh/", ThrottledTokenRefreshView.as_view(), name="token_refresh"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("tenants/<uuid:tenant_id>/api-keys/", APIKeyListCreateView.as_view(), name="api-key-list-create"),
    path("tenants/<uuid:tenant_id>/api-keys/<uuid:key_id>/", APIKeyRevokeView.as_view(), name="api-key-revoke"),
]
