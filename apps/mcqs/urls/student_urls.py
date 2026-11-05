from django.urls import path
from apps.mcqs.views import (
    SubmitCQAttemptView,
    SubmitMCQView,
)

urlpatterns = [
    path("cqs/<int:cq_id>/submit/", SubmitCQAttemptView.as_view(), name="submit-cq"),
    path("mcq/submit/<int:mcq_id>/", SubmitMCQView.as_view(), name="submit-mcq"),
]
