"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
import redis
from django.contrib import admin
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.http import require_GET
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from notifications.rate_limit import get_redis_client
from observability.metrics import metrics_view


@require_GET
def livez(request):
    """Lightweight liveness probe (does not query external dependencies)."""
    return JsonResponse({"status": "ok"}, status=200)


@require_GET
def health_check(request):
    database_status = "ok"
    try:
        connection.ensure_connection()
    except DatabaseError:
        database_status = "unavailable"

    redis_status = "ok"
    try:
        get_redis_client().ping()
    except (redis.RedisError, OSError, ValueError):
        redis_status = "unavailable"

    status_code = 200 if database_status == "ok" and redis_status == "ok" else 503
    overall = "ok" if status_code == 200 else "unavailable"
    return JsonResponse(
        {"status": overall, "database": database_status, "redis": redis_status},
        status=status_code,
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("accounts.urls")),
    path("api/tenants/", include("tenants.urls")),
    path("api/notifications/", include("notifications.urls")),
    path("api/livez/", livez, name="livez"),
    path("api/health/", health_check, name="health"),
    path("metrics", metrics_view, name="metrics"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
