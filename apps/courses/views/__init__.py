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
from .bundles import BundleDetailView, BundleListCreateView

__all__ = [
    # Teacher
    "CategoryListCreateView",
    "CategoryDetailUpdateDeleteView",
    "SubcategoryListCreateView",
    "SubcategoryDetailUpdateDeleteView",
    "BundleListCreateView",
    "BundleDetailView",
    # Student
    "StudentCategorySubCategoryListView",
    "StudentCourseListView",
    "UnauthorizedStudentCourseDetailView",
    "StudentCourseDetailView",
    "StudentMyCoursesView",
    "StudentPurchaseInfoView",
]
