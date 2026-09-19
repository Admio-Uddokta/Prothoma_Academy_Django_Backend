from django.urls import path

from .views import StudentCourseCQViewSet, SubmitCQAttemptView, StudentMyCQAttemptsViewSet, StudentMyMCQAttemptsViewSet
from .views import (
    StudentCQListView,
    StudentDashboardView,
    StudentLessonDetailView,
    StudentPaymentSubmissionDetailView,
    StudentPaymentSubmissionListView,
    StudentMCQAttemptView,
    StudentQuizDetailView,
    StudentQuizListView,
)


from rest_framework.routers import DefaultRouter
router = DefaultRouter()
router.register(r'student/cqs', StudentCourseCQViewSet, basename='student-cqs')
router.register(r'my-cq-attempts', StudentMyCQAttemptsViewSet, basename='student-my-cq-attempts')
router.register(r'my-mcq-attempts', StudentMyMCQAttemptsViewSet, basename='student-my-mcq-attempts')

urlpatterns = router.urls + [
    path('student/cqs/<int:cq_id>/submit/', SubmitCQAttemptView.as_view(), name='submit-cq'),
    path("student/payment-submissions/", StudentPaymentSubmissionListView.as_view(), name="student_payment_submissions"),
    path("student/payment-submissions/<int:submission_id>/", StudentPaymentSubmissionDetailView.as_view(), name="student_payment_submission_detail"),

    # Dashboard
    path("student/dashboard/", StudentDashboardView.as_view(), name="student_dashboard"),

    # Lessons
    path("student/lessons/<int:lesson_id>/", StudentLessonDetailView.as_view(), name="student_lesson_detail"),

    # CQs / MCQs
    path("student/cqs/", StudentCQListView.as_view(), name="student_cq_list"),
    path("student/mcqs/", StudentQuizListView.as_view(), name="student_quiz_list"),
    path("student/mcqs/<int:quiz_id>/", StudentQuizDetailView.as_view(), name="student_quiz_detail"),
    path("student/mcqs/<int:quiz_id>/attempt/", StudentMCQAttemptView.as_view(), name="student_quiz_attempt"),
]
