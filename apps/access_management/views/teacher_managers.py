from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.authentication.models import User, UserRole
from apps.teacher_dashboard.models import TeacherAccess
from apps.access_management.permissions import (
    IsTeacher,
    is_super_admin,
)
from apps.monitor.utils import log_admin_activity
from apps.access_management.serializers import (
    TeacherManagerCardSerializer,
    TeacherManagerCreateSerializer,
    TeacherManagerUpdateSerializer,
    TeacherManagerDetailSerializer,
)
from apps.access_management.default_permissions import (
    get_teacher_manager_permission_matrix,
)
from apps.access_management.common import _paginate
from apps.authentication.utils.common import api_response
from apps.access_management.services import get_target_teacher


class TeacherManagerListCreateView(APIView):
    """
    Teacher Perspective Manager List & Create (Figma #960:15709 & #960:19720).
    - GET: Lists all managers assigned to the teacher (Card Grid view).
    - POST: Creates a new manager assigned to the teacher with Basic Info + Permission Matrix.
    """
    permission_classes = [IsAuthenticated, IsTeacher]

    def get(self, request):
        teacher = get_target_teacher(request)
        teacher_user = getattr(teacher, "user", teacher)

        queryset = (
            User.objects.filter(
                role=UserRole.MANAGER,
                teacher_accesses__teacher=teacher_user,
            )
            .select_related("manager_profile")
            .prefetch_related(
                "teacher_accesses__teacher__teacher_profile",
                "user_system_permissions__permission",
            )
            .order_by("-date_joined")
            .distinct()
        )

        manager_id = (
            request.query_params.get("id")
            or request.query_params.get("manager_id")
            or request.query_params.get("user_id")
        )
        if manager_id and str(manager_id).isdigit():
            queryset = queryset.filter(id=int(manager_id))

        search = request.query_params.get("search")
        if search:
            search = search.strip()
            search_q = (
                Q(email__icontains=search)
                | Q(phone_number__icontains=search)
                | Q(manager_profile__full_name__icontains=search)
                | Q(_initial_full_name__icontains=search)
            )
            if search.isdigit():
                search_q |= Q(id=int(search))
            queryset = queryset.filter(search_q)

        status_filter = request.query_params.get("status")
        if status_filter:
            sf = status_filter.strip().lower()
            if sf == "active":
                queryset = queryset.filter(is_active=True)
            elif sf == "inactive":
                queryset = queryset.filter(is_active=False)

        total_managers = queryset.count()
        active_managers = queryset.filter(is_active=True).count()
        inactive_managers = total_managers - active_managers

        items, pagination = _paginate(request, queryset, default_limit=15)
        data = TeacherManagerCardSerializer(items, many=True, context={"request": request}).data

        return api_response(
            message="Teacher managers retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=data,
            stats={
                "total_managers": total_managers,
                "active_managers": active_managers,
                "inactive_managers": inactive_managers,
            },
            pagination=pagination,
        )

    def post(self, request):
        teacher = get_target_teacher(request)
        serializer = TeacherManagerCreateSerializer(
            data=request.data,
            context={"request": request, "teacher": teacher},
        )
        if not serializer.is_valid():
            return api_response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.save()
        return api_response(
            {
                "status": True,
                "message": "Manager created successfully",
                "data": TeacherManagerDetailSerializer(user, context={"request": request}).data,
            },
            status=status.HTTP_201_CREATED,
        )


class TeacherManagerDetailView(APIView):
    """
    Teacher Perspective Manager Detail, Update, and Delete (Figma #960:19720).
    - GET: Retrieves manager details + 9-resource permission matrix.
    - PUT/PATCH: Updates manager details, active status, and permission matrix.
    - DELETE: Deletes the manager user and revokes teacher access.
    """
    permission_classes = [IsAuthenticated, IsTeacher]

    def _get_manager(self, pk, request, teacher):
        manager_user = get_object_or_404(User, pk=pk, role=UserRole.MANAGER)
        if not is_super_admin(request.user):
            teacher_user = getattr(teacher, "user", teacher)
            has_access = TeacherAccess.objects.filter(grantee=manager_user, teacher=teacher_user).exists()
            if not has_access:
                raise PermissionDenied("You do not have permission to manage this manager.")
        return manager_user

    def get(self, request, pk):
        teacher = get_target_teacher(request)
        manager_user = self._get_manager(pk, request, teacher)
        return api_response(
            {
                "status": True,
                "message": "Manager detail retrieved successfully",
                "data": TeacherManagerDetailSerializer(manager_user, context={"request": request}).data,
            },
            status=status.HTTP_200_OK,
        )

    def put(self, request, pk):
        return self.patch(request, pk)

    def patch(self, request, pk):
        teacher = get_target_teacher(request)
        manager_user = self._get_manager(pk, request, teacher)

        serializer = TeacherManagerUpdateSerializer(
            instance=manager_user,
            data=request.data,
            context={"request": request, "manager_user": manager_user},
        )
        if not serializer.is_valid():
            return api_response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        manager_user = serializer.save()
        return api_response(
            {
                "status": True,
                "message": "Manager updated successfully",
                "data": TeacherManagerDetailSerializer(manager_user, context={"request": request}).data,
            },
            status=status.HTTP_200_OK,
        )

    def delete(self, request, pk):
        teacher = get_target_teacher(request)
        manager_user = self._get_manager(pk, request, teacher)

        with transaction.atomic():
            log_admin_activity(
                request=request,
                action="manager.deleted",
                resource="Teacher Managers",
                description=f"Deleted manager '{manager_user.get_full_name() or manager_user.email}'.",
                details={"manager_id": manager_user.pk, "teacher_id": teacher.pk},
            )
            manager_user.delete()

        return api_response(
            {
                "status": True,
                "message": "Manager deleted successfully",
            },
            status=status.HTTP_200_OK,
        )


class TeacherManagerMatrixTemplateView(APIView):
    """
    Returns default permission matrix template matching Figma #960:19720.
    The 9 resources with View=True, Edit=True, Delete=False, Publish=True.
    Used by frontend when opening the 'Add Manager' form.
    """
    permission_classes = [IsAuthenticated, IsTeacher]

    def get(self, request):
        return api_response(
            {
                "status": True,
                "message": "Default permission matrix template retrieved",
                "data": {
                    "resources": get_teacher_manager_permission_matrix(user=None),
                    "columns": ["resource", "view", "edit", "delete", "publish"],
                },
            },
            status=status.HTTP_200_OK,
        )
