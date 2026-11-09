from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.mcqs.views.teacher import (
    CourseCQAPIView, CourseCQQuestionViewSet, GradeCQAttemptView,
    MCQListView, TeacherCQAttemptViewSet, McqQuestionsView, 
)


router = DefaultRouter()
router.register(r"cq-questions", CourseCQQuestionViewSet, basename="teacher-cq-questions")
router.register(r"cq-attempts", TeacherCQAttemptViewSet, basename="teacher-cq-attempts")

urlpatterns =[
    path("", MCQListView.as_view(), name="teacher_mcq"),
    path("questions/", McqQuestionsView.as_view(), name="teacher_mcq_question"),

    path("cqs/", CourseCQAPIView.as_view(), name="teacher-cqs"),
    # path("cqs-questions/", CourseCQQuestionView.as_view(), name="teacher_mcq_question"),


    path("cqs/<int:pk>/grade/", GradeCQAttemptView.as_view(), name="grade-cq"),
    
] + router.urls
