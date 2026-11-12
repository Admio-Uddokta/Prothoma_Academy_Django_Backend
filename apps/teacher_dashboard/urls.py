from django.urls import path

from .views import (
    AdminDashboardView,
)
urlpatterns = [
    # Admin URLs
    # path('dashboard/', AdminDashboardView.as_view(), name='admin_dashboard'),
    path('', AdminDashboardView.as_view(), name='admin_dashboard_root'),
]
