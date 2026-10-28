from django.urls import path
from apps.monitor.views import AdminActivityLogListView

app_name = "monitor"

urlpatterns = [
    path("activity-logs/", AdminActivityLogListView.as_view(), name="activity_logs"),
]

