from django.urls import path

from .admin_views import (
    AdminDashboardView,
)
urlpatterns = [
    # Admin URLs
    path('admin/dashboard/', AdminDashboardView.as_view(), name='admin_dashboard'),

]
