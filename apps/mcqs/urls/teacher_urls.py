from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.mcqs.views.teacher import (
    CourseCQQuestionViewSet, CourseCQViewSet, GradeCQAttemptView,
    MCQListView, TeacherCQAttemptViewSet, McqQuestionsView,
)


router = DefaultRouter()
router.register(r"cqs", CourseCQViewSet, basename="teacher-cqs")
router.register(r"cq-questions", CourseCQQuestionViewSet, basename="teacher-cq-questions")
router.register(r"cq-attempts", TeacherCQAttemptViewSet, basename="teacher-cq-attempts")

urlpatterns =[
    path("cqs/<int:pk>/grade/", GradeCQAttemptView.as_view(), name="grade-cq"),
    
    path("", MCQListView.as_view(), name="teacher_mcq"),

    path("questions/", McqQuestionsView.as_view(), name="teacher_mcq_question"),
    
] + router.urls
