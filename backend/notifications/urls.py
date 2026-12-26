from django.urls import path

from notifications.views import NotificationDetailView, NotificationListCreateView

urlpatterns = [
    path("", NotificationListCreateView.as_view(), name="notification-list-create"),
    path("<uuid:notification_id>/", NotificationDetailView.as_view(), name="notification-detail"),
]
