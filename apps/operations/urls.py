from django.urls import path
from apps.operations.views import (
    AdminPaymentApprovalListView,
    AdminPaymentStatsView,
    AdminPaymentApprovalActionView,
    AdminPaymentApproveView,
    AdminPaymentRejectView,
    AdminManualEnrollmentListView,
    AdminEnrollmentStatsView,
    AdminEnrollmentDetailActionView,
    AdminEnrollmentActivateView,
    AdminEnrollmentRevokeView,
    AdminStudentSearchListView,
    AdminApprovalListView,
    AdminApprovalStatsView,
    AdminApprovalDetailView,
    AdminApprovalActionView,
    AdminApprovalApproveView,
    AdminApprovalRejectView,
)
from apps.courses.views import StudentCourseListView

app_name = "operations"

urlpatterns = [
    # Payments Dashboard (Figma: OPERATIONS -> Payments #1027:8322)
    path("operations/payments/", AdminPaymentApprovalListView.as_view(), name="payments_list"),
    path("operations/payments/stats/", AdminPaymentStatsView.as_view(), name="payments_stats"),
    path("operations/payments/<int:pk>/", AdminPaymentApprovalActionView.as_view(), name="payment_detail_action"),
    path("operations/payments/<int:pk>/approve/", AdminPaymentApproveView.as_view(), name="payment_approve"),
    path("operations/payments/<int:pk>/reject/", AdminPaymentRejectView.as_view(), name="payment_reject"),

    # Enrollments (Figma: OPERATIONS -> Enrollments #1027:8979)
    path("operations/enrollments/", AdminManualEnrollmentListView.as_view(), name="operations_enrollments_list_create"),
    path("operations/enrollments/stats/", AdminEnrollmentStatsView.as_view(), name="operations_enrollments_stats"),
    path("operations/enrollments/<int:pk>/", AdminEnrollmentDetailActionView.as_view(), name="operations_enrollment_detail_action"),
    path("operations/enrollments/<int:pk>/activate/", AdminEnrollmentActivateView.as_view(), name="operations_enrollment_activate"),
    path("operations/enrollments/<int:pk>/revoke/", AdminEnrollmentRevokeView.as_view(), name="operations_enrollment_revoke"),

    # Lookups (Figma: Seaching Student #1027:6493, course selected #1027:6043)
    path("operations/students/search/", AdminStudentSearchListView.as_view(), name="operations_students_search"),
    path("operations/courses/", StudentCourseListView.as_view(), name="operations_courses_lookup"),
    path("operations/courses/lookup/", StudentCourseListView.as_view(), name="operations_courses_lookup_alias"),


    # Approvals Dashboard (Figma: OPERATIONS -> Approvals #1066:14513 & #1066:15674)
    # Review Approval (#1066:16281), View Approval (#1066:16772), Reject Approval (#1066:17263)
    path("operations/approvals/", AdminApprovalListView.as_view(), name="approvals_list"),
    path("operations/approvals/stats/", AdminApprovalStatsView.as_view(), name="approvals_stats"),
    path("operations/approvals/<int:pk>/", AdminApprovalDetailView.as_view(), name="approval_detail"),
    path("operations/approvals/<int:pk>/action/", AdminApprovalActionView.as_view(), name="approval_action"),
    path("operations/approvals/<int:pk>/approve/", AdminApprovalApproveView.as_view(), name="approval_approve"),
    path("operations/approvals/<int:pk>/reject/", AdminApprovalRejectView.as_view(), name="approval_reject"),
]
