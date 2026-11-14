from django.db.models import Q
from django.http import Http404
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
from apps.courses.serializers import CourseDetailSerializer, CourseListSerializer, CourseWriteSerializer
from apps.courses.models import Course
from apps.authentication.models import UserRole
from apps.teacher_dashboard.models import TeacherAccess
from apps.access_management.approval_views import create_approval, approval_payload

# ==============================================================================
# Category & Subcategory Management Views (Admin / Teacher Dashboard)
# ==============================================================================

class CategoryListCreateView(APIView):
    """
    GET: List all categories with nested subcategories, counts, and search filter for super admins.
         List only assigned categories with nested subcategories, counts, and search filter for teachers and managers.
         Provides metrics: total_categories, total_subcategories.
    POST: Create a new category (Figma: Add Categories modal).
          Permissions: Super Admin, or Admin with 'category.edit'. Teachers blocked (403).
    """
    permission_classes = [IsAuthenticated, CategoryPermission]

    def get(self, request):
        search_query = request.query_params.get("search", "").strip()

        categories = Category.objects.all()

        # Teachers see their directly assigned categories. Managers inherit the
        # categories of the teacher whose access they were granted.
        if request.user.role == UserRole.TEACHER:
            categories = categories.filter(assigned_teachers__user=request.user)
        elif request.user.role == UserRole.MANAGER:
            assigned_teacher_ids = TeacherAccess.objects.filter(
                grantee=request.user
            ).values_list("teacher_id", flat=True)
            categories = categories.filter(assigned_teachers__user_id__in=assigned_teacher_ids)

        categories = categories.prefetch_related(
            "subcategories__courses",
            "subcategories"
        ).distinct()

        # Metrics describe the full scope available to this user, independent
        # of the current search or single-category filter.
        total_categories = categories.count()
        total_subcategories = Subcategory.objects.filter(
            category__in=categories
        ).distinct().count()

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



class CourseListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)
        if user.is_staff or user.is_superuser or getattr(user, "role", "") in (UserRole.SUPER_ADMIN, UserRole.ADMIN):
            courses = Course.objects.select_related("subcategory__category")
        elif profile:
            courses = Course.objects.filter(Q(teacher=profile) | Q(teachers=profile)).select_related("subcategory__category").distinct()
        else:
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        search = request.query_params.get("search", "").strip()
        if search:
            courses = courses.filter(
                Q(name__icontains=search) | Q(slug__icontains=search) |
                Q(description__icontains=search) | Q(subcategory__name__icontains=search) |
                Q(subcategory__category__name__icontains=search)
            ).distinct()
        category_id = request.query_params.get("category_id")
        if category_id:
            courses = courses.filter(subcategory__category_id=category_id)
        subcategory_id = request.query_params.get("subcategory_id")
        if subcategory_id:
            courses = courses.filter(subcategory_id=subcategory_id)
        metrics = {
            "total": courses.count(),
            "active": courses.filter(is_published=True).count(),
            "draft": courses.filter(is_published=False).count(),
        }
        status_filter = request.query_params.get("status", "").lower()
        if status_filter in ("active", "published"):
            courses = courses.filter(is_published=True)
        elif status_filter in ("draft", "unpublished"):
            courses = courses.filter(is_published=False)

        serializer = CourseListSerializer(courses, context={"request": request}, many=True)

        return Response(
            {
                "message": "Course list retrieved successfully",
                "metrics": metrics,
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )

    def post(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)

        if not profile and not (user.is_staff or user.is_superuser):
            return Response(
                {"message": "Teacher profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = CourseWriteSerializer(data=request.data, context={"request": request})

        if serializer.is_valid():
            if getattr(user, "role", "") == UserRole.TEACHER:
                try:
                    payload = approval_payload(request.data)
                except ValueError as exc:
                    return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
                if "teachers" not in payload:
                    payload["teachers"] = [profile.pk]
                approval = create_approval(request, "course", "create", payload)
                return Response({"message": "Course submitted for Prothoma super admin approval.", "approval_id": approval.pk, "status": approval.status}, status=status.HTTP_202_ACCEPTED)
            course = serializer.save()
            data = CourseDetailSerializer(course, context={"request": request}).data
            return Response(
                {
                    "message": "Course created successfully",
                    "data": data
                },
                status=status.HTTP_201_CREATED
            )

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CourseDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, request, course_id):
        user = request.user
        courses = Course.objects.select_related("subcategory__category").prefetch_related(
            "teachers__user", "bundles", "modules__lessons__resources",
            "modules__lessons__mcqs__questions",
            "modules__video_lectures", "modules__course_mcqs__questions", "modules__cqs__questions",
        )
        if user.is_staff or user.is_superuser or getattr(user, "role", "") in (UserRole.SUPER_ADMIN, UserRole.ADMIN):
            return get_object_or_404(courses, pk=course_id)
        profile = getattr(user, "teacher_profile", None)
        if not profile:
            raise Http404
        return get_object_or_404(courses.filter(Q(teacher=profile) | Q(teachers=profile)).distinct(), pk=course_id)

    def get(self, request, course_id):
        course = self.get_object(request, course_id)
        return Response({
            "message": "Course details retrieved successfully",
            "data": CourseDetailSerializer(course, context={"request": request}).data,
        }, status=status.HTTP_200_OK)

    def patch(self, request, course_id):
        course = self.get_object(request, course_id)
        serializer = CourseWriteSerializer(course, data=request.data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        if getattr(request.user, "role", "") == UserRole.TEACHER:
            try:
                payload = approval_payload(request.data)
            except ValueError as exc:
                return Response({"message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            approval = create_approval(request, "course", "update", payload, course.pk)
            return Response({"message": "Course update submitted for Prothoma super admin approval.", "approval_id": approval.pk, "status": approval.status}, status=status.HTTP_202_ACCEPTED)
        course = serializer.save()
        return Response({
            "message": "Course updated successfully",
            "data": CourseDetailSerializer(course, context={"request": request}).data,
        }, status=status.HTTP_200_OK)

    def delete(self, request, course_id):
        course = self.get_object(request, course_id)
        if getattr(request.user, "role", "") == UserRole.TEACHER:
            approval = create_approval(request, "course", "delete", {"name": course.name}, course.pk)
            return Response({"message": "Course deletion submitted for Prothoma super admin approval.", "approval_id": approval.pk, "status": approval.status}, status=status.HTTP_202_ACCEPTED)
        course_name = course.name
        course.delete()
        return Response({"message": f'"{course_name}" deleted successfully'}, status=status.HTTP_200_OK)
