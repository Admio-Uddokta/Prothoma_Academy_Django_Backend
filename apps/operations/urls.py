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
    path("enrollments/", AdminManualEnrollmentListView.as_view(), name="enrollments_list_create"),
    path("operations/enrollments/stats/", AdminEnrollmentStatsView.as_view(), name="operations_enrollments_stats"),
    path("enrollments/stats/", AdminEnrollmentStatsView.as_view(), name="enrollments_stats"),
    path("operations/enrollments/<int:pk>/", AdminEnrollmentDetailActionView.as_view(), name="operations_enrollment_detail_action"),
    path("enrollments/<int:pk>/", AdminEnrollmentDetailActionView.as_view(), name="enrollment_detail_action"),
    path("operations/enrollments/<int:pk>/activate/", AdminEnrollmentActivateView.as_view(), name="operations_enrollment_activate"),
    path("enrollments/<int:pk>/activate/", AdminEnrollmentActivateView.as_view(), name="enrollment_activate"),
    path("operations/enrollments/<int:pk>/revoke/", AdminEnrollmentRevokeView.as_view(), name="operations_enrollment_revoke"),
    path("enrollments/<int:pk>/revoke/", AdminEnrollmentRevokeView.as_view(), name="enrollment_revoke"),

    # Lookups (Figma: Seaching Student #1027:6493, course selected #1027:6043)
    path("operations/students/search/", AdminStudentSearchListView.as_view(), name="operations_students_search"),
    path("students/search/", AdminStudentSearchListView.as_view(), name="students_search"),
    path("operations/courses/", StudentCourseListView.as_view(), name="operations_courses_lookup"),
]

