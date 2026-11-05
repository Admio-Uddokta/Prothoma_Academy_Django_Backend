from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.courses.models import Category, Subcategory
from apps.courses.permissions import CategoryPermission, SubcategoryPermission
from apps.courses.serializers import (
    CategoryCreateUpdateSerializer,
    CategorySubcategorySerializer,
    SubcategoryCreateUpdateSerializer,
    SubcategoryItemSerializer,
)

# ==============================================================================
# Category & Subcategory Management Views (Admin / Teacher Dashboard)
# ==============================================================================

class CategoryListCreateView(APIView):
    """
    GET: List all categories with nested subcategories, counts, and search filter.
         Provides metrics: total_categories, total_subcategories.
    POST: Create a new category (Figma: Add Categories modal).
          Permissions: Super Admin, or Admin with 'category.edit'. Teachers blocked (403).
    """
    permission_classes = [IsAuthenticated, CategoryPermission]

    def get(self, request):
        search_query = request.query_params.get("search", "").strip()

        categories = Category.objects.prefetch_related(
            "subcategories__courses",
            "subcategories"
        ).all()

        cat_id = request.query_params.get("id") or request.query_params.get("category_id")
        if cat_id and str(cat_id).isdigit():
            categories = categories.filter(id=int(cat_id))

        if search_query:
            filter_q = (
                Q(name__icontains=search_query) |
                Q(description__icontains=search_query) |
                Q(subcategories__name__icontains=search_query)
            )
            if search_query.isdigit():
                filter_q |= Q(id=int(search_query))
            categories = categories.filter(filter_q).distinct()

        serializer = CategorySubcategorySerializer(
            categories,
            many=True,
            context={"request": request}
        )

        total_categories = Category.objects.count()
        total_subcategories = Subcategory.objects.count()

        return Response(
            {
                "message": "Category list retrieved successfully",
                "metrics": {
                    "total_categories": total_categories,
                    "total_subcategories": total_subcategories,
                },
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = CategoryCreateUpdateSerializer(
            data=request.data,
            context={"request": request}
        )
        if serializer.is_valid():
            category = serializer.save()
            return Response(
                {
                    "message": "Category created successfully",
                    "data": CategorySubcategorySerializer(
                        category,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CategoryDetailUpdateDeleteView(APIView):
    """
    GET: Retrieve specific category details.
    PATCH/PUT: Update category (name, description).
               Permissions: Super Admin, or Admin with 'category.edit'. Teachers blocked (403).
    DELETE: Delete category (Figma: Delete Categories modal).
            Protected: Cannot delete if subcategories exist!
            Permissions: Super Admin, or Admin with 'category.delete'. Teachers blocked (403).
    """
    permission_classes = [IsAuthenticated, CategoryPermission]

    def get_object(self, pk):
        return get_object_or_404(Category, pk=pk)

    def get(self, request, pk):
        category = self.get_object(pk)
        serializer = CategorySubcategorySerializer(
            category,
            context={"request": request}
        )
        return Response(
            {
                "message": "Category retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        category = self.get_object(pk)
        serializer = CategoryCreateUpdateSerializer(
            category,
            data=request.data,
            partial=True,
            context={"request": request}
        )
        if serializer.is_valid():
            updated = serializer.save()
            return Response(
                {
                    "message": "Category updated successfully",
                    "data": CategorySubcategorySerializer(
                        updated,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_200_OK,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        category = self.get_object(pk)

        # Requirement 5: "kono category te sub category thakle ta delete hobe na."
        subcategories_count = category.subcategories.count()
        if subcategories_count > 0:
            # Check if the only subcategory is the auto-created default 'common' subcategory without courses
            is_only_empty_common = (
                subcategories_count == 1
                and category.subcategories.filter(slug="common", courses__isnull=True).exists()
            )
            if not is_only_empty_common:
                return Response(
                    {
                        "message": f"Cannot delete category '{category.name}' because it contains {subcategories_count} subcategory(ies). Please remove or reassign all subcategories first.",
                        "subcategories_count": subcategories_count,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        category_name = category.name
        category.delete()
        return Response(
            {
                "message": f"Category '{category_name}' deleted successfully.",
            },
            status=status.HTTP_200_OK,
        )


class SubcategoryListCreateView(APIView):
    """
    GET: Flat list of subcategories (Figma: SubCategories screen).
         Supports filtering by ?category_id=<id> (for 'All Categories' dropdown)
         and ?search=<keyword>.
         Provides metrics: total_categories, total_subcategories.
    POST: Create a new subcategory (Figma: Add subCategories modal).
          Permissions: Super Admin, or Admin with 'subcategory.edit'. Teachers blocked (403).
    """
    permission_classes = [IsAuthenticated, SubcategoryPermission]

    def get(self, request):
        search_query = request.query_params.get("search", "").strip()
        category_id = request.query_params.get("category_id")

        subcategories = Subcategory.objects.select_related("category").prefetch_related("courses").all()

        subcat_id = request.query_params.get("id") or request.query_params.get("subcategory_id")
        if subcat_id and str(subcat_id).isdigit():
            subcategories = subcategories.filter(id=int(subcat_id))

        if category_id:
            subcategories = subcategories.filter(category_id=category_id)

        if search_query:
            filter_q = (
                Q(name__icontains=search_query) |
                Q(description__icontains=search_query) |
                Q(category__name__icontains=search_query)
            )
            if search_query.isdigit():
                filter_q |= Q(id=int(search_query)) | Q(category_id=int(search_query))
            subcategories = subcategories.filter(filter_q)

        serializer = SubcategoryItemSerializer(
            subcategories,
            many=True,
            context={"request": request}
        )

        total_categories = Category.objects.count()
        total_subcategories = Subcategory.objects.count()

        return Response(
            {
                "message": "Subcategory list retrieved successfully",
                "metrics": {
                    "total_categories": total_categories,
                    "total_subcategories": total_subcategories,
                },
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        serializer = SubcategoryCreateUpdateSerializer(
            data=request.data,
            context={"request": request}
        )
        if serializer.is_valid():
            subcategory = serializer.save()
            return Response(
                {
                    "message": "Subcategory created successfully",
                    "data": SubcategoryItemSerializer(
                        subcategory,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class SubcategoryDetailUpdateDeleteView(APIView):
    """
    GET: Retrieve specific subcategory details.
    PATCH/PUT: Update subcategory (name, description, category).
               Permissions: Super Admin, or Admin with 'subcategory.edit'. Teachers blocked (403).
    DELETE: Delete subcategory.
            Protected: Cannot delete if courses exist!
            Permissions: Super Admin, or Admin with 'subcategory.delete'. Teachers blocked (403).
    """
    permission_classes = [IsAuthenticated, SubcategoryPermission]

    def get_object(self, pk):
        return get_object_or_404(Subcategory, pk=pk)

    def get(self, request, pk):
        subcategory = self.get_object(pk)
        serializer = SubcategoryItemSerializer(
            subcategory,
            context={"request": request}
        )
        return Response(
            {
                "message": "Subcategory retrieved successfully",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        subcategory = self.get_object(pk)
        serializer = SubcategoryCreateUpdateSerializer(
            subcategory,
            data=request.data,
            partial=True,
            context={"request": request}
        )
        if serializer.is_valid():
            updated = serializer.save()
            return Response(
                {
                    "message": "Subcategory updated successfully",
                    "data": SubcategoryItemSerializer(
                        updated,
                        context={"request": request}
                    ).data,
                },
                status=status.HTTP_200_OK,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        subcategory = self.get_object(pk)

        # Requirement 4: "kono sub category te cource thakle sei sub category delete hobe na."
        courses_count = subcategory.courses.count()
        if courses_count > 0:
            return Response(
                {
                    "message": f"Cannot delete subcategory '{subcategory.name}' because it contains {courses_count} course(s). Please remove or reassign all courses first.",
                    "courses_count": courses_count,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        name = subcategory.name
        subcategory.delete()
        return Response(
            {
                "message": f"Subcategory '{name}' deleted successfully.",
            },
            status=status.HTTP_200_OK,
        )

