from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.mcqs.views import (
    CourseCQQuestionViewSet, CourseCQViewSet, GradeCQAttemptView,
    MCQListView, TeacherCQAttemptViewSet,
)

router = DefaultRouter()
router.register(r"cqs", CourseCQViewSet, basename="teacher-cqs")
router.register(r"cq-questions", CourseCQQuestionViewSet, basename="teacher-cq-questions")
router.register(r"cq-attempts", TeacherCQAttemptViewSet, basename="teacher-cq-attempts")

urlpatterns = router.urls + [
    path("cqs/<int:pk>/grade/", GradeCQAttemptView.as_view(), name="grade-cq"),
    path("mcqs/", MCQListView.as_view(), name="teacher_mcq_list"),
    path("mcqs/create/", MCQListView.as_view(), name="teacher_create_mcq"),
    path("mcqs/update/", MCQListView.as_view(), name="teacher_update_mcq"),
    path("mcqs/delete/", MCQListView.as_view(), name="teacher_delete_mcq"),
]
