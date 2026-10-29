from django.urls import path
from apps.operations.views import (
    AdminPaymentApprovalListView,
    AdminPaymentStatsView,
    AdminPaymentApprovalActionView,
    AdminPaymentApproveView,
    AdminPaymentRejectView,
    AdminManualEnrollmentListView,
)

app_name = "operations"

urlpatterns = [
    # Payments Dashboard (Figma: OPERATIONS -> Payments #1027:8322)
    path("operations/payments/", AdminPaymentApprovalListView.as_view(), name="payments_list"),
    path("operations/payments/stats/", AdminPaymentStatsView.as_view(), name="payments_stats"),
    path("operations/payments/<int:pk>/", AdminPaymentApprovalActionView.as_view(), name="payment_detail_action"),
    path("operations/payments/<int:pk>/approve/", AdminPaymentApproveView.as_view(), name="payment_approve"),
    path("operations/payments/<int:pk>/reject/", AdminPaymentRejectView.as_view(), name="payment_reject"),

    # Approvals aliases (Figma: OPERATIONS -> Approvals)
    # path("approvals/", AdminPaymentApprovalListView.as_view(), name="approvals_list"),
    # path("approvals/<int:pk>/", AdminPaymentApprovalActionView.as_view(), name="approval_action"),

    # Enrollments (Figma: OPERATIONS -> Enrollments)
    path("enrollments/", AdminManualEnrollmentListView.as_view(), name="enrollments_list_create"),
]
