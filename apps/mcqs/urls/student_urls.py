from django.urls import path
from apps.mcqs.views.student import SubmitCQAttemptView, SubmitMCQView

urlpatterns = [
    path("cqs/<int:cq_id>/submit/", SubmitCQAttemptView.as_view(), name="submit-cq"),
    path("<int:mcq_id>/submit/", SubmitMCQView.as_view(), name="submit-mcq"),
]
