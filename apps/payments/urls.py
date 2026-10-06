from django.urls import path

from apps.payments.views import (
    StudentPaymentSubmissionListView,
    StudentSubmitPaymentFormView,
)

app_name = "payments"

urlpatterns = [
    #=========================================#
    #          For Student Dashboard          #
    #=========================================#
    path("student/courses/<int:course_id>/submit-payment-form/", StudentSubmitPaymentFormView.as_view(), name="student_submit_payment_form"),
    path("student/payment-history/", StudentPaymentSubmissionListView.as_view(), name="student_payment_history"),



    #=========================================#
    #          For Teacher Dashboard          #
    #=========================================#
]
