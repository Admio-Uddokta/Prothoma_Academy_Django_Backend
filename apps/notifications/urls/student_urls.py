from django.urls import path
from apps.notifications.views import (
    StudentNotificationListView,
    StudentNotificationReadAllView,
    StudentNotificationReadView,
)

urlpatterns = [
    path("", StudentNotificationListView.as_view(), name="student_notification_list"),
    path("read-all/", StudentNotificationReadAllView.as_view(), name="student_notification_read_all"),
    path("<int:notification_id>/read/", StudentNotificationReadView.as_view(), name="student_notification_read"),
]
