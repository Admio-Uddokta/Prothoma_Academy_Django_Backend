from django.urls import path

from apps.payments.views import (
    # StudentPaymentSubmissionDetailView,
    StudentPaymentSubmissionListView,
    StudentSubmitPaymentFormView,
)

app_name = "payments"

urlpatterns = [

    path("student/courses/<int:course_id>/submit-payment-form/", StudentSubmitPaymentFormView.as_view(), name="student_submit_payment_form"),

    # path(
    #     "student/payment-submissions-details/<int:course_id>/",
    #     StudentPaymentSubmissionDetailView.as_view(),
    #     name="student_payment_submission_detail",
    # ),
    path("student/payment-history/", StudentPaymentSubmissionListView.as_view(), name="student_payment_history"),
]
