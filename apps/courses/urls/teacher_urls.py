from django.urls import path
from apps.courses.views import (
    CategoryListCreateView,
    CategoryDetailUpdateDeleteView,
    SubcategoryListCreateView,
    SubcategoryDetailUpdateDeleteView,
)

from apps.courses.views.teacher import CourseDetailView, CourseListView
from apps.courses.views.bundles import BundleDetailView, BundleListCreateView

urlpatterns = [
    # Categories (List with search & metrics / Create)
    path("categories/", CategoryListCreateView.as_view(), name="category_list_create"),
    path("categories/<int:pk>/", CategoryDetailUpdateDeleteView.as_view(), name="category_detail_update_delete"),
    # Subcategories (Flat list with search & category_id filter / Create)
    path("subcategories/", SubcategoryListCreateView.as_view(), name="subcategory_list_create"),
    path("subcategories/<int:pk>/", SubcategoryDetailUpdateDeleteView.as_view(), name="subcategory_detail_update_delete"),

    # Courses (List with search & filters / Create)
    path("list/", CourseListView.as_view(), name="teacher_course_list"),
    path("<int:course_id>/", CourseDetailView.as_view(), name="teacher_course_detail"),

    # Bundle management
    path("bundles/", BundleListCreateView.as_view(), name="teacher_bundle_list_create"),
    path("bundles/<int:pk>/", BundleDetailView.as_view(), name="teacher_bundle_detail"),
]
