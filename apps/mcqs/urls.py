from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.mcqs.views import (
    StudentCQListView, StudentCourseCQViewSet, StudentMCQAttemptView,
    StudentMyCQAttemptsViewSet, StudentMyMCQAttemptsViewSet, SubmitCQAttemptView,SubmitMCQView,
)

app_name = "mcqs"

# router = DefaultRouter()
# router.register(r"student/cqs", StudentCourseCQViewSet, basename="student-cqs")
# router.register(r"my-cq-attempts", StudentMyCQAttemptsViewSet, basename="student-my-cq-attempts")
# router.register(r"my-mcq-attempts", StudentMyMCQAttemptsViewSet, basename="student-my-mcq-attempts")

urlpatterns = router.urls + [
    path("student/cqs/<int:cq_id>/submit/", SubmitCQAttemptView.as_view(), name="submit-cq"),
    # path("student/cqs/", StudentCQListView.as_view(), name="student_cq_list"),
    # path("student/mcqs/", StudentMCQListView.as_view(), name="student_mcq_list"),
    # path("student/mcqs/<int:mcq_id>/", StudentMCQDetailView.as_view(), name="student_mcq_detail"),

    path("student/mcq/submit/<int:mcq_id>/",SubmitMCQView.as_view(), name="submit-mcq"),
    # path("student/mcqs/<int:mcq_id>/attempt/", StudentMCQAttemptView.as_view(), name="student_mcq_attempt"),
]
