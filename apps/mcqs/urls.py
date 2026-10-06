from django.urls import path

from apps.mcqs.views import (
    SubmitCQAttemptView,
    SubmitMCQView,
)

app_name = "mcqs"

urlpatterns = [
    #=========================================#
    #          For Student Dashboard          #
    #=========================================#
    path("student/cqs/<int:cq_id>/submit/", SubmitCQAttemptView.as_view(), name="submit-cq"),
    path("student/mcq/submit/<int:mcq_id>/", SubmitMCQView.as_view(), name="submit-mcq"),



    #=========================================#
    #          For Teacher Dashboard          #
    #=========================================#
]
