from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import UserRole
from apps.teacher_dashboard.models import TeacherProfile
from apps.access_management.permissions import HasCustomPermission
from apps.access_management.common import _paginate
from apps.authentication.utils.common import api_response
from apps.access_management.services import (
    get_aggregated_institutions,
    get_aggregated_levels,
    get_aggregated_groups,
    format_lookup_response,
)


class AdminInstitutionListView(APIView):
    """
    GET: List distinct institutions aggregated from StudentProfile and TeacherProfile.
    Supports filtering by search query, role (teacher/student), custom ordering, and pagination.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        role = request.query_params.get("role")
        search = request.query_params.get("search")
        ordering = request.query_params.get("ordering")
        results = get_aggregated_institutions(search=search, role=role, ordering=ordering)
        return format_lookup_response(request, results, entity_name="Institution")


class AdminLevelListView(APIView):
    """
    GET: List distinct student levels (e.g. Class 9, Class 10, HSC) aggregated from StudentProfile.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        search = request.query_params.get("search")
        results = get_aggregated_levels(search=search)
        return format_lookup_response(request, results, entity_name="Level")


class AdminGroupListView(APIView):
    """
    GET: List distinct student groups (e.g. Science, Commerce, Arts) aggregated from StudentProfile.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        search = request.query_params.get("search")
        results = get_aggregated_groups(search=search)
        return format_lookup_response(request, results, entity_name="Group")


class AdminTeacherSearchListView(APIView):
    """
    GET: Search teachers for Manager assignment (showing top 3 or custom limit).
    Matches Figma: 'Add/edit manager - searching teacher showing top 3'.
    Returns matching teachers with avatar, name, email, phone, and institution.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("user.view")]

    def get(self, request):
        search = (
            request.query_params.get("search")
            or request.query_params.get("q")
            or ""
        ).strip()
        try:
            limit = int(request.query_params.get("limit", 5))
        except (ValueError, TypeError):
            limit = 5

        queryset = TeacherProfile.objects.select_related("user").filter(user__role=UserRole.TEACHER)

        category_name = (
            request.query_params.get("category_name")
            or request.query_params.get("category")
            or ""
        ).strip()
        if category_name:
            queryset = queryset.filter(
                assigned_categories__name__iexact=category_name,
            ).distinct()

        teacher_id = (
            request.query_params.get("id")
            or request.query_params.get("teacher_id")
            or request.query_params.get("user_id")
        )
        if teacher_id and str(teacher_id).isdigit():
            t_id = int(teacher_id)
            queryset = queryset.filter(Q(id=t_id) | Q(user_id=t_id))

        if search:
            search_q = (
                Q(full_name__icontains=search)
                | Q(user__email__icontains=search)
                | Q(user__phone_number__icontains=search)
                | Q(teacher_institution__icontains=search)
            )
            if search.isdigit():
                s_id = int(search)
                search_q |= Q(id=s_id) | Q(user_id=s_id)
            queryset = queryset.filter(search_q)

        queryset = queryset.order_by("full_name")[:limit]

        results = []
        for tp in queryset:
            avatar_url = None
            if tp.profile_picture:
                avatar_url = request.build_absolute_uri(tp.profile_picture.url)

            results.append({
                "id": tp.id,
                "user_id": tp.user_id,
                "name": tp.full_name or (tp.user.get_full_name() if tp.user else "") or tp.user.email,
                "email": tp.user.email if tp.user else "",
                "phone_number": tp.user.phone_number if tp.user else "",
                "avatar": avatar_url,
                "institution": tp.teacher_institution or "",
                "qualification": tp.teacher_qualification or "",
                "subjects": tp.teacher_subject or [],
            })

        return api_response(
            message="Teacher search results retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=results,
        )

