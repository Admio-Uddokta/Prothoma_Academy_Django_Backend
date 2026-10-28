from django.urls import path
from apps.operations.views import (
    AdminPaymentApprovalListView,
    AdminPaymentApprovalActionView,
    AdminManualEnrollmentListView,
)

app_name = "operations"

urlpatterns = [
    # Payments
    path("payments/", AdminPaymentApprovalListView.as_view(), name="payments_list"),
    path("payments/<int:pk>/", AdminPaymentApprovalActionView.as_view(), name="payment_action"),

    # Approvals
    path("approvals/", AdminPaymentApprovalListView.as_view(), name="approvals_list"),
    path("approvals/<int:pk>/", AdminPaymentApprovalActionView.as_view(), name="approval_action"),

    # Enrollments
    path("enrollments/", AdminManualEnrollmentListView.as_view(), name="enrollments_list_create"),
]

