from django.urls import path
from apps.courses.views import (
    StudentCategoryListView,
    StudentSubCategoryListView,
    StudentBundleDetailView,
    StudentBundleListView,
    StudentClaimCertificateView,
    StudentCourseDetailView,
    StudentCourseListView,
    StudentEnrollView,
    StudentMyCoursesView,
    StudentPurchaseInfoView,
    StudentSubmitPaymentView,
)

app_name = "courses"

urlpatterns = [
    # Student Courses
    path("student/categories/", StudentCategoryListView.as_view(), name="student_category_list"),
    path("student/sub-categories/", StudentSubCategoryListView.as_view(), name="student_sub_category_list"),

    # All Courses
    path("student/courses/", StudentCourseListView.as_view(), name="student_course_list"),  
    path("student/courses/<str:course_slug>/", StudentCourseDetailView.as_view(), name="student_course_detail"),
    path("student/courses/<str:course_slug>/enroll/", StudentEnrollView.as_view(), name="student_enroll"),
    path("student/courses/<str:course_slug>/purchase/", StudentPurchaseInfoView.as_view(), name="student_purchase_info"),
    path("student/courses/<str:course_slug>/submit-payment/", StudentSubmitPaymentView.as_view(), name="student_submit_payment"),

    # Student My Courses
    path("student/my-courses/", StudentMyCoursesView.as_view(), name="student_my_courses"),

    # Course Details for authorizrd students
    path("student/courses/<str:course_slug>/details/", StudentCourseDetailView.as_view(), name="student_course_details"),
    path("student/courses/<int:course_id>/claim-certificate/", StudentClaimCertificateView.as_view(), name="student_claim_certificate"),

    # Student Bundles
    path("student/bundles/", StudentBundleListView.as_view(), name="student_bundle_list"),
    path("student/bundles/<str:bundle_slug>/", StudentBundleDetailView.as_view(), name="student_bundle_detail"),
]