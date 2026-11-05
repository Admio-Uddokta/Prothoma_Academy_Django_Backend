from django.urls import path
from rest_framework.routers import DefaultRouter

from .admin_views import (
    AdminBundleDetailView,
    AdminBundleListCreateView,
    AdminDashboardView,
    AdminDeviceSessionListView,
    AdminEnrollmentDetailView,
    AdminEnrollmentListView,
    AdminOTPListView,
    AdminPaymentSubmissionListView,
    AdminStudentListView,
    AdminTeacherCategoryUpdateView,
    AdminTeacherListView,
    AdminUserDetailView,
    AdminUserListView,
)
from .views import (
    CategoryCreateView,
    CategorySubcategoryListView,
    CategoryUpdateDeleteView,
    CourseCQQuestionViewSet,
    CourseCQViewSet,
    CourseListView,
    GradeCQAttemptView,
    LessonListView,
    MCQListView,
    ModuleListView,
    ModuleVideoLectureView,
    NextResourceIdView,
    SubcategoryCreateView,
    SubcategoryDetailUpdateDeleteView,
    TeacherCQAttemptViewSet,
)

router = DefaultRouter()
router.register(r'cqs', CourseCQViewSet, basename='teacher-cqs')
router.register(r'cq-questions', CourseCQQuestionViewSet, basename='teacher-cq-questions')
router.register(r'cq-attempts', TeacherCQAttemptViewSet, basename='teacher-cq-attempts')

urlpatterns = router.urls + [
    path('cqs/<int:pk>/grade/', GradeCQAttemptView.as_view(), name='grade-cq'),


    # Course URLs
    path('course-list/', CourseListView.as_view(), name='teacher_course_list'),
    path('course-detail/', CourseListView.as_view(), name='teacher_course_detail'),
    path('create-course/', CourseListView.as_view(), name='teacher_create_course'),
    path('update-course/', CourseListView.as_view(), name='teacher_update_course'),
    path('delete-course/', CourseListView.as_view(), name='teacher_delete_course'),

    # Module URLs
    path('module-list/', ModuleListView.as_view(), name='teacher_module_list'),
    path('module-detail/', ModuleListView.as_view(), name='teacher_module_detail'),
    path('create-module/', ModuleListView.as_view(), name='teacher_create_module'),
    path('update-module/', ModuleListView.as_view(), name='teacher_update_module'),
    path('delete-module/', ModuleListView.as_view(), name='teacher_delete_module'),

    # Lesson URLs
    path('lesson-list/', LessonListView.as_view(), name='teacher_lesson_list'),
    path('lesson-detail/', LessonListView.as_view(), name='teacher_lesson_detail'),
    path('create-lesson/', LessonListView.as_view(), name='teacher_create_lesson'),
    path('update-lesson/', LessonListView.as_view(), name='teacher_update_lesson'),
    path('delete-lesson/', LessonListView.as_view(), name='teacher_delete_lesson'),
    path('next-resource-id/', NextResourceIdView.as_view(), name='teacher_next_resource_id'),
    path('module-video-lectures/', ModuleVideoLectureView.as_view(), name='teacher_module_video_lectures'),

    # MCQ URLs
    path('mcq-list/', MCQListView.as_view(), name='teacher_mcq_list'),
    path('mcq-detail/', MCQListView.as_view(), name='teacher_mcq_detail'),
    path('create-mcq/', MCQListView.as_view(), name='teacher_create_mcq'),
    path('update-mcq/', MCQListView.as_view(), name='teacher_update_mcq'),
    path('delete-mcq/', MCQListView.as_view(), name='teacher_delete_mcq'),

    # Admin URLs
    path('admin/dashboard/', AdminDashboardView.as_view(), name='admin_dashboard'),
   
    path('admin/bundles/', AdminBundleListCreateView.as_view(), name='admin_bundle_list_create'),
    path('admin/bundles/<int:pk>/', AdminBundleDetailView.as_view(), name='admin_bundle_detail'),
]
