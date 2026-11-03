from django.urls import path
from apps.courses.views import (
    StudentCategorySubCategoryListView,
    StudentCourseDetailView,
    StudentCourseListView,
    StudentMyCoursesView,
    StudentPurchaseInfoView,
    UnauthorizedStudentCourseDetailView,
    # Category and Subcategory Management Views
    CategoryListCreateView,
    CategoryDetailUpdateDeleteView,
    SubcategoryListCreateView,
    SubcategoryDetailUpdateDeleteView,
    StudentCategorySubCategoryListView,
)

app_name = "courses"

urlpatterns = [
    #=========================================#
    #          For Student Dashboard          #
    #=========================================#
    # Student Courses
    path("student/categories/sub-categories/", StudentCategorySubCategoryListView.as_view(), name="student_category_sub-category_list"),
    # All Courses
    path("student/courses/", StudentCourseListView.as_view(), name="student_course_list"),  
    path("student/courses/<str:course_slug>/", UnauthorizedStudentCourseDetailView.as_view(), name="unauthorized_student_course_detail"),
    path("student/courses/<str:course_slug>/purchase/", StudentPurchaseInfoView.as_view(), name="student_purchase_info"),
    # Student My Courses
    path("student/my-courses/", StudentMyCoursesView.as_view(), name="student_my_courses"),
    # Course Details for authorized students
    path("student/courses/<str:course_slug>/details/", StudentCourseDetailView.as_view(), name="student_course_details"),

    #=================================================#
    #      Category & Subcategory Management URLs     #
    #=================================================#
    # Categories (List with search & metrics / Create)
    path("administrator/categories/", CategoryListCreateView.as_view(), name="category_list_create"),
    # Category Detail (Retrieve, Update, Delete)
    path("administrator/categories/<int:pk>/", CategoryDetailUpdateDeleteView.as_view(), name="category_detail_update_delete"),

    # Subcategories (Flat list with search & category_id filter / Create)
    path("administrator/subcategories/", SubcategoryListCreateView.as_view(), name="subcategory_list_create"),
    # Subcategory Detail (Retrieve, Update, Delete)
    path("administrator/subcategories/<int:pk>/", SubcategoryDetailUpdateDeleteView.as_view(), name="subcategory_detail_update_delete"),

]
