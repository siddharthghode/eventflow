from django.urls import path

from tenants.views import TenantListCreateView

urlpatterns = [path("", TenantListCreateView.as_view(), name="tenant-list-create")]
