from django.urls import path

from apps.notifications.views import (
    StudentNotificationListView,
    StudentNotificationReadAllView,
    StudentNotificationReadView,
)

app_name = "notifications"

urlpatterns = [
    #=========================================#
    #          For Student Dashboard          #
    #=========================================#
    path("student/notifications/", StudentNotificationListView.as_view(), name="student_notification_list"),
    path("student/notifications/read-all/", StudentNotificationReadAllView.as_view(), name="student_notification_read_all"),
    path("student/notifications/<int:notification_id>/read/", StudentNotificationReadView.as_view(), name="student_notification_read"),



    #=========================================#
    #          For Teacher Dashboard          #
    #=========================================#
]
