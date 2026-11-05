from django.urls import path
from apps.notifications.views import (
    AdminNotificationListView,
    AdminNotificationReadAllView,
    AdminNotificationReadView,
    AnnouncementDetailView,
    AnnouncementListCreateView,
    AnnouncementMetaView,
)

urlpatterns = [
    path("list/", AdminNotificationListView.as_view(), name="admin_notification_list"),
    path("read-all/", AdminNotificationReadAllView.as_view(), name="admin_notification_read_all"),
    path("<int:pk>/read/", AdminNotificationReadView.as_view(), name="admin_notification_read"),
    path("announcements/", AnnouncementListCreateView.as_view(), name="announcement_list_create"),
    path("announcements/meta/", AnnouncementMetaView.as_view(), name="announcement_meta"),
    path("announcements/<int:pk>/", AnnouncementDetailView.as_view(), name="announcement_detail"),
]
