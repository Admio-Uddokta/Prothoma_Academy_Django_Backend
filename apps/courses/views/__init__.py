from .student import (
    StudentCategorySubCategoryListView,
    StudentCourseDetailView,
    StudentCourseListView,
    StudentMyCoursesView,
    StudentPurchaseInfoView,
    UnauthorizedStudentCourseDetailView,
)
from .teacher import (
    CategoryDetailUpdateDeleteView,
    CategoryListCreateView,
    SubcategoryDetailUpdateDeleteView,
    SubcategoryListCreateView,
)

__all__ = [
    # Teacher
    "CategoryListCreateView",
    "CategoryDetailUpdateDeleteView",
    "SubcategoryListCreateView",
    "SubcategoryDetailUpdateDeleteView",
    # Student
    "StudentCategorySubCategoryListView",
    "StudentCourseListView",
    "UnauthorizedStudentCourseDetailView",
    "StudentCourseDetailView",
    "StudentMyCoursesView",
    "StudentPurchaseInfoView",
]
