from django.core.cache import cache
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import User, UserRole
from apps.access_management.models import (
    SystemPermission,
    UserSystemPermission,
    RoleSystemPermission,
)
from apps.access_management.default_permissions import (
    DEFAULT_PERMISSIONS,
    ROLE_DEFAULT_PERMISSIONS,
    get_role_permission_matrix,
    get_effective_role_permissions,
    seed_default_permissions,
)
from apps.access_management.permissions import (
    IsAdmin,
    clear_user_permission_cache,
    has_custom_permission,
    is_super_admin,
)
from apps.monitor.utils import log_admin_activity
from apps.access_management.serializers import (
    SystemPermissionSerializer,
    UserPermissionMatrixSaveSerializer,
    UserSummarySerializer,
)
from apps.authentication.utils.common import api_error, api_response


class SystemPermissionListView(APIView):
    """List all registered system permissions."""
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        permissions = SystemPermission.objects.filter(is_active=True).order_by("module", "codename")
        serializer = SystemPermissionSerializer(permissions, many=True)
        return api_response(
            message="System permissions retrieved successfully",
            status_code=status.HTTP_200_OK,
            total_permissions=permissions.count(),
            permissions=serializer.data,
        )


class RoleDefaultPermissionsView(APIView):
    """
    GET: List default preset permissions for each role or retrieve a single role.
    POST/PUT/PATCH: Save modified default permissions for a role (Figma: Modify Default Permission [Save Permission]).
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def put(self, request, role_name=None):
        return self.post(request, role_name=role_name)

    def patch(self, request, role_name=None):
        return self.post(request, role_name=role_name)

    def get(self, request, role_name=None):
        target_role = (role_name or request.query_params.get("role") or "").strip().lower()

        if target_role:
            if target_role not in ROLE_DEFAULT_PERMISSIONS:
                return Response(
                    {"message": f"Role '{target_role}' not found. Available roles: {list(ROLE_DEFAULT_PERMISSIONS.keys())}"},
                    status=status.HTTP_404_NOT_FOUND,
                )
            role_data = ROLE_DEFAULT_PERMISSIONS[target_role]
            effective_perms = get_effective_role_permissions(target_role)
            is_super = "*" in effective_perms
            total_count = len(DEFAULT_PERMISSIONS) if is_super else len(effective_perms)
            matrix = get_role_permission_matrix(target_role)

            data = {
                "role": target_role,
                "name": role_data["name"],
                "description": role_data["description"],
                "is_super_admin": is_super,
                "total_assigned": total_count,
                "matrix": matrix,
            }
            return api_response(
                message="Role default permissions retrieved successfully",
                status_code=status.HTTP_200_OK,
                data=data,
            )

        data = {}
        for r_key, r_val in ROLE_DEFAULT_PERMISSIONS.items():
            effective_perms = get_effective_role_permissions(r_key)
            is_super = "*" in effective_perms
            total_count = len(DEFAULT_PERMISSIONS) if is_super else len(effective_perms)
            data[r_key] = {
                "name": r_val["name"],
                "description": r_val["description"],
                "total_assigned": total_count,
            }

        return api_response(
            message="Role default permissions retrieved successfully",
            status_code=status.HTTP_200_OK,
            data={"roles": data},
        )

    def post(self, request, role_name=None):
        if not (is_super_admin(request.user) or getattr(request.user, "role", "") == UserRole.ADMIN or has_custom_permission(request.user, "permission.edit")):
            return api_error(
                message="Super Admin or Admin access or 'permission.edit' required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        target_role = (role_name or request.data.get("role") or request.query_params.get("role") or "").strip().lower()
        if not target_role or target_role not in ROLE_DEFAULT_PERMISSIONS:
            return api_error(
                message=f"Valid role required. Available: {list(ROLE_DEFAULT_PERMISSIONS.keys())}",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if target_role == "super_admin":
            return api_error(
                message="Super Admin role permissions are absolute and cannot be modified.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        # Ensure SystemPermission records exist in DB
        if SystemPermission.objects.count() == 0:
            seed_default_permissions()

        serializer = UserPermissionMatrixSaveSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                message="Invalid data provided.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        target_codenames = serializer.get_target_codenames()
        valid_perms = {
            p.codename: p
            for p in SystemPermission.objects.filter(codename__in=target_codenames, is_active=True)
        }
        if len(valid_perms) < len(target_codenames):
            seed_default_permissions()
            valid_perms = {
                p.codename: p
                for p in SystemPermission.objects.filter(codename__in=target_codenames, is_active=True)
            }

        with transaction.atomic():
            RoleSystemPermission.objects.filter(role=target_role).delete()
            new_objs = [
                RoleSystemPermission(
                    role=target_role,
                    permission=perm,
                    updated_by=request.user,
                )
                for perm in valid_perms.values()
            ]
            RoleSystemPermission.objects.bulk_create(new_objs, ignore_conflicts=True)
            cache.delete(f"system_perms:role:{target_role}")
            cache.clear()

            log_admin_activity(
                request=request,
                action="role_permission.updated",
                resource="Roles & Permissions",
                description=f"Updated default permissions for role '{target_role}' ({len(new_objs)} granted).",
                details={
                    "role": target_role,
                    "granted_codenames": sorted(list(valid_perms.keys())),
                },
            )

        role_data = ROLE_DEFAULT_PERMISSIONS[target_role]
        effective_perms = set(valid_perms.keys())
        matrix = get_role_permission_matrix(target_role, granted_override=effective_perms)
        data = {
            "role": target_role,
            "name": role_data["name"],
            "description": role_data["description"],
            "is_super_admin": False,
            "total_assigned": len(effective_perms),
            "matrix": matrix,
        }
        return api_response(
            message=f"Default permissions for role '{target_role}' updated successfully",
            status_code=status.HTTP_200_OK,
            data=data,
        )


class UserPermissionMatrixView(APIView):
    """
    GET: Retrieve user's permission matrix matching Figma table.
    POST/PUT/PATCH: Update user's permissions via matrix checkboxes or flat codenames.
    """
    permission_classes = [IsAuthenticated]

    def put(self, request, user_id):
        return self.post(request, user_id=user_id)

    def patch(self, request, user_id):
        return self.post(request, user_id=user_id)

    def get(self, request, user_id):
        if not (is_super_admin(request.user) or getattr(request.user, "role", "") == UserRole.ADMIN or has_custom_permission(request.user, "permission.view")):
            return Response({"message": "Permission denied. 'permission.view' required."}, status=status.HTTP_403_FORBIDDEN)

        target_user = get_object_or_404(User, pk=user_id)
        is_super = bool(target_user.is_superuser or target_user.role == "super_admin")

        assigned_codenames = set(
            UserSystemPermission.objects.filter(
                user=target_user,
                permission__is_active=True,
            ).values_list("permission__codename", flat=True)
        )

        effective_codenames = (
            assigned_codenames
            if assigned_codenames
            else get_effective_role_permissions(target_user.role)
        )
        matrix = get_role_permission_matrix(
            role_name=target_user.role,
            granted_override=None if is_super else effective_codenames,
        )
        total_assigned = (
            len(DEFAULT_PERMISSIONS)
            if is_super
            else len(effective_codenames)
        )

        data = {
            "user": UserSummarySerializer(target_user, context={"request": request}).data,
            "role": target_user.role,
            "is_super_admin": is_super,
            "total_assigned": total_assigned,
            "matrix": matrix,
        }
        return api_response(
            message="User permission matrix retrieved successfully",
            status_code=status.HTTP_200_OK,
            data=data,
        )

    def post(self, request, user_id):
        if not (is_super_admin(request.user) or getattr(request.user, "role", "") == UserRole.ADMIN or has_custom_permission(request.user, "permission.edit")):
            return api_error(
                message="Super Admin or Admin access or 'permission.edit' required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        target_user = get_object_or_404(User, pk=user_id)

        if SystemPermission.objects.count() == 0:
            seed_default_permissions()

        serializer = UserPermissionMatrixSaveSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                message="Invalid data provided.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        target_codenames = serializer.get_target_codenames()
        valid_perms = {
            p.codename: p
            for p in SystemPermission.objects.filter(codename__in=target_codenames, is_active=True)
        }
        if len(valid_perms) < len(target_codenames):
            seed_default_permissions()
            valid_perms = {
                p.codename: p
                for p in SystemPermission.objects.filter(codename__in=target_codenames, is_active=True)
            }

        with transaction.atomic():
            UserSystemPermission.objects.filter(user=target_user).delete()
            new_objs = [
                UserSystemPermission(
                    user=target_user,
                    permission=perm,
                    granted_by=request.user,
                )
                for perm in valid_perms.values()
            ]
            UserSystemPermission.objects.bulk_create(new_objs, ignore_conflicts=True)
            clear_user_permission_cache(target_user.pk)

            log_admin_activity(
                request=request,
                action="permission.matrix_updated",
                resource="Roles & Permissions",
                description=f"Updated permissions matrix for user '{target_user.get_full_name() or target_user.email}' ({len(new_objs)} granted).",
                details={
                    "target_user_id": target_user.pk,
                    "target_email": target_user.email,
                    "granted_codenames": sorted(list(valid_perms.keys())),
                },
            )

        return self.get(request, user_id)
