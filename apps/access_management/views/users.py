from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import User, UserRole
from apps.courses.models import Category
from apps.teacher_dashboard.models import TeacherProfile
from apps.access_management.permissions import (
    HasCustomPermission,
    has_custom_permission,
)
from apps.monitor.utils import log_admin_activity
from apps.access_management.serializers import (
    AdminUserManagementSerializer,
    UserSummarySerializer,
)
from apps.authentication.utils.common import api_error, api_response
from apps.access_management.common import (
    _paginate,
    get_user_management_stats,
)
from apps.access_management.services import (
    update_managed_user,
)


class AdminUserStatsView(APIView):
    """
    GET /api/administrator/users/stats/
    Returns 6 overview metric cards for User Management dashboard:
    Total User, Student, Teacher, Manager, Admin, Super Admin.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        status_filter = request.query_params.get("status")
        stats_data = get_user_management_stats(status_filter=status_filter)
        return api_response(
            message="User management stats retrieved successfully",
            status_code=status.HTTP_200_OK,
            cards=stats_data["cards"],
            stats=stats_data["stats"],
        )


class AdminUserManagementListView(APIView):
    """
    GET: List users with role, status, institution, level, group, and date filters.
    POST: Create user with role-based information (Figma Add Users modal).
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        queryset = (
            User.objects.all()
            .select_related("student_profile", "teacher_profile", "manager_profile")
            .prefetch_related("teacher_accesses__teacher__teacher_profile")
            .order_by("-date_joined")
        )

        role = request.query_params.get("role")
        if role:
            queryset = queryset.filter(role=role.strip())

        is_active = request.query_params.get("status")
        if is_active is not None:
            val = str(is_active).strip().lower()
            if val in ("active", "true", "1"):
                queryset = queryset.filter(is_active=True)
            elif val in ("inactive", "false", "0"):
                queryset = queryset.filter(is_active=False)

        institution = request.query_params.get("institution")
        if institution:
            queryset = queryset.filter(
                Q(student_profile__student_institution__iexact=institution.strip())
                | Q(teacher_profile__teacher_institution__iexact=institution.strip())
            )

        level = request.query_params.get("level") or request.query_params.get("class_level")
        if level:
            queryset = queryset.filter(student_profile__student_level__iexact=level.strip())

        group = request.query_params.get("group") or request.query_params.get("student_group")
        if group:
            queryset = queryset.filter(student_profile__student_group__iexact=group.strip())

        # Date filtering (single date: date/selected_date, or range: start_date & end_date)
        date_param = (
            request.query_params.get("date")
            or request.query_params.get("selected_date")
            or request.query_params.get("select_date")
        )
        start_date = request.query_params.get("start_date")
        end_date = request.query_params.get("end_date")

        if date_param:
            try:
                date_clean = date_param.strip().split("T")[0]
                parsed = parse_date(date_clean)
                if parsed:
                    queryset = queryset.filter(date_joined__date=parsed)
            except Exception:
                pass
        else:
            if start_date:
                try:
                    parsed_start = parse_date(start_date.strip().split("T")[0])
                    if parsed_start:
                        queryset = queryset.filter(date_joined__date__gte=parsed_start)
                except Exception:
                    pass
            if end_date:
                try:
                    parsed_end = parse_date(end_date.strip().split("T")[0])
                    if parsed_end:
                        queryset = queryset.filter(date_joined__date__lte=parsed_end)
                except Exception:
                    pass

        user_id = request.query_params.get("id") or request.query_params.get("user_id")
        if user_id and str(user_id).isdigit():
            queryset = queryset.filter(id=int(user_id))

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            search_q = (
                Q(email__icontains=search)
                | Q(phone_number__icontains=search)
                | Q(student_profile__full_name__icontains=search)
                | Q(teacher_profile__full_name__icontains=search)
                | Q(manager_profile__full_name__icontains=search)
            )
            if search.isdigit():
                search_q |= Q(id=int(search))
            queryset = queryset.filter(search_q)

        items, pagination = _paginate(request, queryset, default_limit=15)
        data = UserSummarySerializer(items, many=True, context={"request": request}).data

        extra_kwargs = {}
        if request.query_params.get("include_stats") == "true":
            stats_data = get_user_management_stats(status_filter=is_active)
            extra_kwargs["cards"] = stats_data["cards"]
            extra_kwargs["stats"] = stats_data["stats"]

        response_data = {
            "success": True,
            "message": "User list retrieved successfully",
            "data": data,
            "pagination": pagination,
        }
        response_data.update(extra_kwargs)
        return Response(response_data, status=status.HTTP_200_OK)

    def post(self, request):
        if not has_custom_permission(request.user, "user.edit"):
            return api_error("Permission denied. 'user.edit' required.")

        serializer = AdminUserManagementSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return api_error(serializer.errors)

        fresh_user = serializer.save()
        return Response({
            "message": "User created successfully",
            "data": UserSummarySerializer(fresh_user, context={"request": request}).data,
        }, status=status.HTTP_201_CREATED)


class AdminUserManagementDetailView(APIView):
    """Retrieve, update, or delete user account."""
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request, pk):
        user = get_object_or_404(
            User.objects.select_related("student_profile", "teacher_profile", "manager_profile")
            .prefetch_related("teacher_accesses__teacher__teacher_profile"),
            pk=pk,
        )
        return Response({"data": UserSummarySerializer(user, context={"request": request}).data}, status=status.HTTP_200_OK)

    def put(self, request, pk):
        return self.patch(request, pk)

    def patch(self, request, pk):
        if not has_custom_permission(request.user, "user.edit"):
            return Response({"message": "Permission denied. 'user.edit' required."}, status=status.HTTP_403_FORBIDDEN)

        user = get_object_or_404(User, pk=pk)
        fresh_user = update_managed_user(
            user=user,
            data=request.data,
            files=request.FILES,
            request=request,
        )
        return Response({
            "message": "User updated successfully",
            "data": UserSummarySerializer(fresh_user, context={"request": request}).data,
        }, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        if not has_custom_permission(request.user, "user.delete"):
            return Response({"message": "Permission denied. 'user.delete' required."}, status=status.HTTP_403_FORBIDDEN)

        user = get_object_or_404(User, pk=pk)
        if user.pk == request.user.pk:
            return Response({"message": "You cannot delete your own account."}, status=status.HTTP_400_BAD_REQUEST)

        user_info = f"{user.get_full_name() or user.email} (ID: {user.pk})"
        user.delete()

        log_admin_activity(
            request=request,
            action="user.deleted",
            resource="User Management",
            description=f"Deleted user '{user_info}'.",
        )
        return Response({"message": "User deleted successfully"}, status=status.HTTP_200_OK)


class TeacherAssignedCategoriesView(APIView):
    """Replace the categories assigned to a teacher."""
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def put(self, request, pk):
        if not has_custom_permission(request.user, "user.edit"):
            return Response(
                {"message": "Permission denied. 'user.edit' required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        teacher = get_object_or_404(User, pk=pk, role=UserRole.TEACHER)
        category_ids = request.data.get("assigned_categories")
        if not isinstance(category_ids, list):
            return Response(
                {"assigned_categories": "Provide a list of category IDs."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if any(isinstance(category_id, bool) or not str(category_id).isdigit() for category_id in category_ids):
            return Response(
                {"assigned_categories": "Every category ID must be a positive integer."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        category_ids = list(dict.fromkeys(int(category_id) for category_id in category_ids))
        categories = Category.objects.filter(pk__in=category_ids).order_by("name")
        if categories.count() != len(category_ids):
            return Response(
                {"assigned_categories": "One or more category IDs do not exist."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            profile, _ = TeacherProfile.objects.get_or_create(user=teacher)
            profile.assigned_categories.set(categories)

        assigned_categories = list(
            profile.assigned_categories.order_by("name").values("id", "name")
        )
        log_admin_activity(
            request=request,
            action="teacher.categories_assigned",
            resource="User Management",
            description=f"Updated assigned categories for teacher '{teacher.email or teacher.pk}'.",
            details={"teacher_id": teacher.pk, "category_ids": category_ids},
        )
        return Response(
            {
                "message": "Teacher categories updated successfully.",
                "data": {
                    "teacher_id": teacher.pk,
                    "assigned_categories": assigned_categories,
                },
            },
            status=status.HTTP_200_OK,
        )
