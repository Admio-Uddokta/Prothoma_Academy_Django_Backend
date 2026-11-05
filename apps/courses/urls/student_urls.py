from django.urls import path
from apps.courses.views import (
    StudentCategorySubCategoryListView,
    StudentCourseDetailView,
    StudentCourseListView,
    StudentMyCoursesView,
    StudentPurchaseInfoView,
    UnauthorizedStudentCourseDetailView,
)

urlpatterns = [
    # When included at path('courses/', include('...student_urls'))
    path("", StudentCourseListView.as_view(), name="student_course_list"),
    path("categories/sub-categories/", StudentCategorySubCategoryListView.as_view(), name="student_category_sub-category_list"),
    path("my-courses/", StudentMyCoursesView.as_view(), name="student_my_courses"),
    path("my-courses/<str:course_slug>/", UnauthorizedStudentCourseDetailView.as_view(), name="unauthorized_student_course_detail"),
    path("my-courses/<str:course_slug>/purchase/", StudentPurchaseInfoView.as_view(), name="student_purchase_info"),
    path("my-courses/<str:course_slug>/details/", StudentCourseDetailView.as_view(), name="student_course_details"),
]
