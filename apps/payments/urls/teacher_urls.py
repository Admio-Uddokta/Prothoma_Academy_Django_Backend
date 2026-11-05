from django.urls import path
from apps.courses.views import StudentCourseListView
from apps.payments.views.teacher import (
    AdminEnrollmentActivateView,
    AdminEnrollmentDetailActionView,
    AdminEnrollmentRevokeView,
    AdminEnrollmentStatsView,
    AdminManualEnrollmentListView,
    AdminPaymentApprovalActionView,
    AdminPaymentApprovalListView,
    AdminPaymentApproveView,
    AdminPaymentRejectView,
    AdminPaymentStatsView,
    AdminStudentSearchListView,
)

urlpatterns = [
    # Payments Dashboard
    path("list/", AdminPaymentApprovalListView.as_view(), name="teacher_payments_list"),
    path("stats/", AdminPaymentStatsView.as_view(), name="teacher_payments_stats"),
    path("<int:pk>/", AdminPaymentApprovalActionView.as_view(), name="teacher_payment_detail_action"),
    path("<int:pk>/approve/", AdminPaymentApproveView.as_view(), name="teacher_payment_approve"),
    path("<int:pk>/reject/", AdminPaymentRejectView.as_view(), name="teacher_payment_reject"),

    # Enrollments
    path("enrollments/", AdminManualEnrollmentListView.as_view(), name="teacher_enrollments_list_create"),
    path("enrollments/stats/", AdminEnrollmentStatsView.as_view(), name="teacher_enrollments_stats"),
    path("enrollments/<int:pk>/", AdminEnrollmentDetailActionView.as_view(), name="teacher_enrollment_detail_action"),
    path("enrollments/<int:pk>/activate/", AdminEnrollmentActivateView.as_view(), name="teacher_enrollment_activate"),
    path("enrollments/<int:pk>/revoke/", AdminEnrollmentRevokeView.as_view(), name="teacher_enrollment_revoke"),

    # Student & Course Lookups for Enrollment modal
    path("students/search/", AdminStudentSearchListView.as_view(), name="teacher_students_search"),
    path("courses/", StudentCourseListView.as_view(), name="teacher_courses_lookup"),
]
