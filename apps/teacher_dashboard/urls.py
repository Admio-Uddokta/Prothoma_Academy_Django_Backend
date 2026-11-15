from django.urls import path

from .views import (
    AdminDashboardFinancialView,
    AdminDashboardAcademicView,
    AdminDashboardOperationsView,
    AdminDashboardPerformanceView,
)
urlpatterns = [
    # Admin URLs (split dashboard endpoints)
    path('financial/', AdminDashboardFinancialView.as_view(), name='admin_dashboard_financial'),
    path('academic/', AdminDashboardAcademicView.as_view(), name='admin_dashboard_academic'),
    path('operations/', AdminDashboardOperationsView.as_view(), name='admin_dashboard_operations'),
    path('performance/', AdminDashboardPerformanceView.as_view(), name='admin_dashboard_performance'),
]
