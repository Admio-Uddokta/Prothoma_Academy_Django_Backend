from django.urls import path

from apps.payments.views import (
    StudentPaymentSubmissionDetailView,
    StudentPaymentSubmissionListView,
    StudentSubmitPaymentView,
)

app_name = "payments"

urlpatterns = [
    path(
        "student/payment-submissions/",
        StudentPaymentSubmissionListView.as_view(),
        name="student_payment_submissions",
    ),

    path("student/courses/<str:course_slug>/submit-payment/", StudentSubmitPaymentView.as_view(), name="student_submit_payment"),

    path(
        "student/payment-submissions/<int:submission_id>/",
        StudentPaymentSubmissionDetailView.as_view(),
        name="student_payment_submission_detail",
    ),
    path("student/payment-history/", StudentPaymentSubmissionListView.as_view(), name="student_payment_history"),
]
