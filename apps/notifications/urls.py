from django.urls import path

from apps.notifications.views import (
    AdminNotificationListView,
    AdminNotificationReadAllView,
    AdminNotificationReadView,
    AnnouncementDetailView,
    AnnouncementListCreateView,
    AnnouncementMetaView,
    StudentNotificationListView,
    StudentNotificationReadAllView,
    StudentNotificationReadView,
)

app_name = "notifications"

urlpatterns = [
    # =========================================================================
    # Unified Management Notifications (Admin, Manager & Teacher - Figma #1259:2505)
    # =========================================================================
    path("administrator/notifications/", AdminNotificationListView.as_view(), name="admin_notification_list"),
    path("administrator/notifications/read-all/", AdminNotificationReadAllView.as_view(), name="admin_notification_read_all"),
    path("administrator/notifications/<int:pk>/read/", AdminNotificationReadView.as_view(), name="admin_notification_read"),

    # =========================================================================
    # Announcements & Broadcasts (Figma #1213:2313 - Create Announcement Modal)
    # =========================================================================
    path("administrator/announcements/", AnnouncementListCreateView.as_view(), name="announcement_list_create"),
    path("administrator/announcements/meta/", AnnouncementMetaView.as_view(), name="announcement_meta"),
    path("administrator/announcements/<int:pk>/", AnnouncementDetailView.as_view(), name="announcement_detail"),

    # =========================================================================
    # Student Notification URLs (Backward-compatible)
    # =========================================================================
    path("student/notifications/", StudentNotificationListView.as_view(), name="student_notification_list"),
    path("student/notifications/read-all/", StudentNotificationReadAllView.as_view(), name="student_notification_read_all"),
    path("student/notifications/<int:notification_id>/read/", StudentNotificationReadView.as_view(), name="student_notification_read"),
]
