from django.urls import path
from apps.operations.views import (
    AdminApprovalActionView,
    # AdminApprovalApproveView,
    AdminApprovalDetailView,
    AdminApprovalListView,
    AdminApprovalRejectView,
    AdminApprovalStatsView,
    AdminDeviceSessionDetailView,
    AdminDeviceSessionListView,
    AdminDeviceSessionRevokeView,
    AdminOTPListView,
)

urlpatterns = [
    # Approvals
    path("approvals/", AdminApprovalListView.as_view(), name="teacher_approvals_list"),
    path("approvals/stats/", AdminApprovalStatsView.as_view(), name="teacher_approvals_stats"),
    path("approvals/<int:pk>/", AdminApprovalDetailView.as_view(), name="teacher_approval_detail"),
    path("approvals/<int:pk>/action/", AdminApprovalActionView.as_view(), name="teacher_approval_action"),
    # path("approvals/<int:pk>/approve/", AdminApprovalApproveView.as_view(), name="teacher_approval_approve"),
    path("approvals/<int:pk>/reject/", AdminApprovalRejectView.as_view(), name="teacher_approval_reject"),

    # Device Sessions
    path("device-sessions/", AdminDeviceSessionListView.as_view(), name="teacher_device_sessions_list"),
    path("device-sessions/<int:pk>/", AdminDeviceSessionDetailView.as_view(), name="teacher_device_session_detail"),
    path("device-sessions/<int:pk>/revoke/", AdminDeviceSessionRevokeView.as_view(), name="teacher_device_session_revoke"),

    # OTPs
    path("otps/", AdminOTPListView.as_view(), name="teacher_otps_list"),
]
