from rest_framework.permissions import BasePermission

from accounts.models import APIKey
from tenants.models import Tenant


class TenantContextPermission(BasePermission):
    """Resolve a user's tenant membership or the tenant bound to an API key."""

    message = "This request is not authorized for the selected tenant."

    def has_permission(self, request, view):
        if isinstance(request.auth, APIKey):
            requested_tenant = request.headers.get("X-Tenant-ID")
            if requested_tenant and str(request.auth.tenant_id) != requested_tenant:
                return False
            request.tenant = request.auth.tenant
            return True

        tenant_id = request.headers.get("X-Tenant-ID")
        if not tenant_id:
            self.message = "X-Tenant-ID is required when authenticating with a JWT."
            return False

        tenant = Tenant.objects.filter(pk=tenant_id, memberships__user=request.user).first()
        if tenant is None:
            return False

        request.tenant = tenant
        return True
