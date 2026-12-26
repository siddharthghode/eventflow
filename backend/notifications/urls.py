from django.urls import path

from notifications.views import NotificationDetailView, NotificationListCreateView, NotificationSummaryView

urlpatterns = [
    path("summary/", NotificationSummaryView.as_view(), name="notification-summary"),
    path("", NotificationListCreateView.as_view(), name="notification-list-create"),
    path("<uuid:notification_id>/", NotificationDetailView.as_view(), name="notification-detail"),
]
