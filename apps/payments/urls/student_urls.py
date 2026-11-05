from django.urls import path
from apps.payments.views.student import (
    StudentPaymentSubmissionListView,
    StudentSubmitPaymentFormView,
)

urlpatterns = [
    path("courses/<int:course_id>/submit-payment-form/", StudentSubmitPaymentFormView.as_view(), name="student_submit_payment_form"),
    path("payment-history/", StudentPaymentSubmissionListView.as_view(), name="student_payment_history"),
]
