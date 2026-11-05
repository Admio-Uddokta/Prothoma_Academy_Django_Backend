from django.urls import path

from .admin_views import (
    AdminBundleDetailView,
    AdminBundleListCreateView,
    AdminDashboardView,
)
urlpatterns = [
    # Admin URLs
    path('admin/dashboard/', AdminDashboardView.as_view(), name='admin_dashboard'),

    path('admin/bundles/', AdminBundleListCreateView.as_view(), name='admin_bundle_list_create'),
    path('admin/bundles/<int:pk>/', AdminBundleDetailView.as_view(), name='admin_bundle_detail'),
]
