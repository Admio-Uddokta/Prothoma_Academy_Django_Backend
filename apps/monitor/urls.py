from django.urls import path
from apps.monitor.views import (
    ActivityLogListView,
    ActivityStatsView,
    ActivityLogDetailView,
)

app_name = "monitor"

urlpatterns = [
    path("activity-logs/", ActivityLogListView.as_view(), name="activity_logs"),
    path("activity-logs/stats/", ActivityStatsView.as_view(), name="activity_logs_stats"),
    path("activity-logs/<int:pk>/", ActivityLogDetailView.as_view(), name="activity_logs_detail"),
]
