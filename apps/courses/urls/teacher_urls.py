from django.urls import path
from apps.courses.views import (
    CategoryListCreateView,
    CategoryDetailUpdateDeleteView,
    SubcategoryListCreateView,
    SubcategoryDetailUpdateDeleteView,
)

urlpatterns = [
    # Categories (List with search & metrics / Create)
    path("categories/", CategoryListCreateView.as_view(), name="category_list_create"),
    path("categories/<int:pk>/", CategoryDetailUpdateDeleteView.as_view(), name="category_detail_update_delete"),
    # Subcategories (Flat list with search & category_id filter / Create)
    path("subcategories/", SubcategoryListCreateView.as_view(), name="subcategory_list_create"),
    path("subcategories/<int:pk>/", SubcategoryDetailUpdateDeleteView.as_view(), name="subcategory_detail_update_delete"),
]
