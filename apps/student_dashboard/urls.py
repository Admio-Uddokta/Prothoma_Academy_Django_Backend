from django.urls import path

from .views import (
    StudentDashboardView,
    StudentLessonDetailView,
)
from .learning_views import StudentLessonProgressView, StudentModuleVideoProgressView

urlpatterns = [
    # Dashboard
    path("student/dashboard/", StudentDashboardView.as_view(), name="student_dashboard"),

    # Lessons
    # path("student/lessons/<int:lesson_id>/", StudentLessonDetailView.as_view(), name="student_lesson_detail"),
    # path("student/lessons/<int:lesson_id>/progress/", StudentLessonProgressView.as_view(), name="student_lesson_progress"),
    # path("student/video-lectures/<int:video_id>/progress/", StudentModuleVideoProgressView.as_view(), name="student_module_video_progress"),

]
