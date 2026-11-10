from django.urls import path
from apps.payments.views.student import (
    StudentPaymentSubmissionListView,
    StudentSubmitPaymentFormView,
)

urlpatterns = [
    path("<int:course_id>/submit-payment-form/", StudentSubmitPaymentFormView.as_view(), name="student_submit_payment_form"),
    path("history/", StudentPaymentSubmissionListView.as_view(), name="student_payment_history"),
]
