from django.urls import path

from .views import StudentCourseCQViewSet, SubmitCQAttemptView, StudentMyCQAttemptsViewSet, StudentMyMCQAttemptsViewSet
from .views import (
    StudentCQListView,
    StudentClaimCertificateView,
    StudentCourseDetailView,
    StudentCourseListView,
    StudentDashboardView,
    StudentEnrollView,
    StudentLessonDetailView,
    StudentMyCoursesView,
    StudentPurchaseInfoView,
    StudentPaymentSubmissionDetailView,
    StudentPaymentSubmissionListView,
    StudentMCQAttemptView,
    StudentQuizDetailView,
    StudentQuizListView,
    StudentSubmitPaymentView,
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
    
    
    # Courses / content
    path("student/courses/", StudentCourseListView.as_view(), name="student_course_list"),
    path("student/courses/<str:course_slug>/", StudentCourseDetailView.as_view(), name="student_course_detail"),
    path("student/courses/<str:course_slug>/enroll/", StudentEnrollView.as_view(), name="student_enroll"),
    path("student/courses/<str:course_slug>/purchase/", StudentPurchaseInfoView.as_view(), name="student_purchase_info"),
    path("student/courses/<str:course_slug>/submit-payment/", StudentSubmitPaymentView.as_view(), name="student_submit_payment"),
    path("student/dashboard/", StudentDashboardView.as_view(), name="student_dashboard"),
    path("student/my-courses/", StudentMyCoursesView.as_view(), name="student_my_courses"),
    path("student/lessons/<int:lesson_id>/", StudentLessonDetailView.as_view(), name="student_lesson_detail"),
    path("student/cqs/", StudentCQListView.as_view(), name="student_cq_list"),
    path("student/mcqs/", StudentQuizListView.as_view(), name="student_quiz_list"),
    path("student/mcqs/<int:quiz_id>/", StudentQuizDetailView.as_view(), name="student_quiz_detail"),
    path("student/mcqs/<int:quiz_id>/attempt/", StudentMCQAttemptView.as_view(), name="student_quiz_attempt"),
    path("student/courses/<int:course_id>/claim-certificate/", StudentClaimCertificateView.as_view(), name="student_claim_certificate"),
]
