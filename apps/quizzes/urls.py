from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.quizzes.views import (
    StudentCQListView, StudentCourseCQViewSet, StudentMCQAttemptView,
    StudentMyCQAttemptsViewSet, StudentMyMCQAttemptsViewSet, StudentQuizDetailView,
    StudentQuizListView, SubmitCQAttemptView,
)

app_name = "quizzes"

router = DefaultRouter()
router.register(r"student/cqs", StudentCourseCQViewSet, basename="student-cqs")
router.register(r"my-cq-attempts", StudentMyCQAttemptsViewSet, basename="student-my-cq-attempts")
router.register(r"my-mcq-attempts", StudentMyMCQAttemptsViewSet, basename="student-my-mcq-attempts")

urlpatterns = router.urls + [
    path("student/cqs/<int:cq_id>/submit/", SubmitCQAttemptView.as_view(), name="submit-cq"),
    path("student/cqs/", StudentCQListView.as_view(), name="student_cq_list"),
    path("student/mcqs/", StudentQuizListView.as_view(), name="student_quiz_list"),
    path("student/mcqs/<int:quiz_id>/", StudentQuizDetailView.as_view(), name="student_quiz_detail"),
    path("student/mcqs/<int:quiz_id>/attempt/", StudentMCQAttemptView.as_view(), name="student_quiz_attempt"),
]
