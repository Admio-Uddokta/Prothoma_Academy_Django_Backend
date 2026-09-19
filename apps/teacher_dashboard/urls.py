from django.urls import path
from .views import CourseCQViewSet, CourseCQQuestionViewSet, TeacherCQAttemptViewSet, GradeCQAttemptView
from .views import (
    CourseListView,
    SubcategoryCreateView, SubcategoryDetailUpdateDeleteView,
    CategorySubcategoryListView, CategoryCreateView, CategoryUpdateDeleteView, ModuleListView, LessonListView,
    NextResourceIdView,
    ModuleVideoLectureView,
    QuizListView
)
from .admin_views import (
    AdminDashboardView,
    AdminBundleDetailView,
    AdminBundleListCreateView,
    AdminCertificateListView,
    AdminDeviceSessionListView,
    AdminEnrollmentListView, AdminEnrollmentDetailView,
    AdminOTPListView,
    AdminPaymentInstructionDetailView,
    AdminPaymentInstructionListCreateView,
    AdminPaymentSubmissionListView,
    AdminStudentListView,
    AdminTeacherCategoryUpdateView,
    AdminTeacherListView,
    AdminUserDetailView,
    AdminUserListView,
)


from rest_framework.routers import DefaultRouter
router = DefaultRouter()
router.register(r'cqs', CourseCQViewSet, basename='teacher-cqs')
router.register(r'cq-questions', CourseCQQuestionViewSet, basename='teacher-cq-questions')
router.register(r'cq-attempts', TeacherCQAttemptViewSet, basename='teacher-cq-attempts')

urlpatterns = router.urls + [
    path('cqs/<int:pk>/grade/', GradeCQAttemptView.as_view(), name='grade-cq'),
   
   
    # Course and Subcategory URLs
    path('category-subcategory-list/', CategorySubcategoryListView.as_view(), name='teacher_category_subcategory_list'),
    path('categories/create/', CategoryCreateView.as_view(), name='teacher_category_create'),
    path('categories/<int:pk>/', CategoryUpdateDeleteView.as_view(), name='teacher_category_update_delete'),
    path('create-subcategory/', SubcategoryCreateView.as_view(), name='teacher_create_subcategory'),
    path('subcategories/<int:pk>/', SubcategoryDetailUpdateDeleteView.as_view(), name='subcategory-detail-update-delete'),
    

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
    path('mcq-list/', QuizListView.as_view(), name='teacher_quiz_list'),
    path('mcq-detail/', QuizListView.as_view(), name='teacher_quiz_detail'),
    path('create-mcq/', QuizListView.as_view(), name='teacher_create_quiz'),
    path('update-mcq/', QuizListView.as_view(), name='teacher_update_quiz'),
    path('delete-mcq/', QuizListView.as_view(), name='teacher_delete_quiz'),

    # Admin URLs
    path('admin/dashboard/', AdminDashboardView.as_view(), name='admin_dashboard'),
    path('admin/users/', AdminUserListView.as_view(), name='admin_user_list'),
    path('admin/users/<int:pk>/', AdminUserDetailView.as_view(), name='admin_user_detail'),
    path('admin/teachers/', AdminTeacherListView.as_view(), name='admin_teacher_list'),
    path('admin/teachers/<int:pk>/categories/', AdminTeacherCategoryUpdateView.as_view(), name='admin_teacher_categories'),
    path('admin/students/', AdminStudentListView.as_view(), name='admin_student_list'),
    path('admin/device-sessions/', AdminDeviceSessionListView.as_view(), name='admin_device_session_list'),
    path('admin/otps/', AdminOTPListView.as_view(), name='admin_otp_list'),
    path('admin/payment-submissions/', AdminPaymentSubmissionListView.as_view(), name='admin_payment_submission_list'),
    path('admin/payment-submissions/<int:pk>/', AdminPaymentSubmissionListView.as_view(), name='admin_payment_submission_detail'),
    path('admin/enrollments/', AdminEnrollmentListView.as_view(), name='admin_enrollment_list'),
    path('admin/enrollments/<int:pk>/', AdminEnrollmentDetailView.as_view(), name='admin_enrollment_detail'),
    path('admin/certificates/', AdminCertificateListView.as_view(), name='admin_certificate_list'),
    path('admin/payment-instructions/', AdminPaymentInstructionListCreateView.as_view(), name='admin_payment_instruction_list'),
    path('admin/payment-instructions/<int:pk>/', AdminPaymentInstructionDetailView.as_view(), name='admin_payment_instruction_detail'),
    path('admin/bundles/', AdminBundleListCreateView.as_view(), name='admin_bundle_list_create'),
    path('admin/bundles/<int:pk>/', AdminBundleDetailView.as_view(), name='admin_bundle_detail'),
]
