from django.urls import path
from apps.monitor.views import (
    ActivityLogListView,
    ActivityStatsView,
    # ActivityLogDetailView,
)

app_name = "monitor"

urlpatterns = [
    path("monitor/activity-logs/", ActivityLogListView.as_view(), name="activity_logs"),
    path("monitor/activity-logs/stats/", ActivityStatsView.as_view(), name="activity_logs_stats"),
    # path("monitor/activity-logs/<int:pk>/", ActivityLogDetailView.as_view(), name="activity_logs_detail"),
]
