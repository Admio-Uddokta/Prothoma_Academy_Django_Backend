"""
apps/access_management/permissions.py

Role-based access control (RBAC) and Granular Custom Permissions for Prothoma Academy.
Provides DRF BasePermission classes and utility helper functions to verify user roles
and dynamic SystemPermission codenames.
"""

from django.core.cache import cache
from rest_framework.permissions import BasePermission, SAFE_METHODS
from rest_framework.exceptions import PermissionDenied

from apps.authentication.models import UserRole


CACHE_TIMEOUT = 300  # Cache user permissions for 5 minutes


# ==============================================================================
# Granular Custom Permission Helpers (SystemPermission)
# ==============================================================================

def clear_user_permission_cache(user_id: int):
    """Invalidate cached permission codenames for a given user ID."""
    cache.delete(f"system_perms:user:{user_id}")


def get_user_permission_codenames(user) -> set[str]:
    """
    Returns a set of active permission codenames granted to the user.
    If superadmin / superuser, returns {"*"} representing all permissions.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return set()

    if user.is_superuser or getattr(user, "role", "") == UserRole.SUPER_ADMIN:
        return {"*"}

    # Staff teachers get the admin permission preset even if user-specific
    # teacher permissions were snapshotted when their account was created.
    if getattr(user, "role", "") == UserRole.TEACHER and user.is_staff:
        from apps.access_management.default_permissions import get_effective_role_permissions
        return get_effective_role_permissions(UserRole.ADMIN)

    if not getattr(user, "pk", None):
        from apps.access_management.default_permissions import get_effective_role_permissions
        role = getattr(user, "role", None)
        return get_effective_role_permissions(role) if role else set()

    cache_key = f"system_perms:user:{user.id}"
    cached = cache.get(cache_key)
    if cached is not None:
        return set(cached)

    from apps.access_management.models import UserSystemPermission

    codenames = set(
        UserSystemPermission.objects.filter(
            user=user,
            permission__is_active=True,
        ).values_list("permission__codename", flat=True)
    )

    # Staff teachers use the admin preset when no individual permissions override it.
    role = getattr(user, "role", None)
    if role == UserRole.TEACHER and user.is_staff:
        role = UserRole.ADMIN

    # Fallback to role-based default permissions if no individual custom overrides exist
    if not codenames:
        from apps.access_management.default_permissions import get_effective_role_permissions
        if role:
            codenames = get_effective_role_permissions(role)

    cache.set(cache_key, list(codenames), timeout=CACHE_TIMEOUT)
    return set(codenames)


def has_custom_permission(user, *codenames: str, require_all: bool = False) -> bool:
    """
    Check if the user has been granted the specified custom permission codename(s).
    Superadmins always evaluate to True.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return False

    granted = get_user_permission_codenames(user)
    if "*" in granted:
        return True

    if not codenames:
        return True

    target_codenames = {c.strip().lower() for c in codenames if c}
    if require_all:
        return target_codenames.issubset(granted)
    return bool(target_codenames & granted)


def check_custom_permission(user, *codenames: str, require_all: bool = False, error_message: str = None):
    """
    Raise PermissionDenied if user does not possess the custom permission(s).
    Useful for inline controller/view checks.
    """
    if not has_custom_permission(user, *codenames, require_all=require_all):
        if not error_message:
            needed = ", ".join(codenames)
            error_message = f"You do not have the required permission: [{needed}]."
        raise PermissionDenied(error_message)


# ==============================================================================
# DRF Permission Classes for Custom Permissions
# ==============================================================================

class HasCustomPermission(BasePermission):
    """
    DRF BasePermission class for checking custom codenames.
    Usage:
        permission_classes = [IsAuthenticated, HasCustomPermission("payment.approve")]
        permission_classes = [IsAuthenticated, HasCustomPermission("course.create", "course.publish")]
    """
    def __init__(self, *codenames: str, require_all: bool = False):
        self.codenames = [c.strip().lower() for c in codenames if c]
        self.require_all = require_all
        needed = ", ".join(self.codenames)
        self.message = f"Permission denied. Required privilege: [{needed}]."

    def __call__(self):
        return self

    def has_permission(self, request, view):
        return has_custom_permission(request.user, *self.codenames, require_all=self.require_all)


def require_permission(*codenames: str, require_all: bool = False):
    """
    Factory helper that returns a DRF BasePermission class for the given codename(s).
    Usage:
        permission_classes = [IsAuthenticated, require_permission("payment.approve")]
    """
    class SpecificPermission(BasePermission):
        needed = ", ".join(codenames)
        message = f"Permission denied. Required privilege: [{needed}]."

        def has_permission(self, request, view):
            return has_custom_permission(request.user, *codenames, require_all=require_all)

    return SpecificPermission


# ==============================================================================
# Helper Functions (সরাসরি views, services বা serializers-এ রোল যাচাই করার জন্য)
# ==============================================================================

def is_super_admin(user) -> bool:
    """Check if the user is an authenticated and active super admin."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    return bool(user.is_superuser or user.role == UserRole.SUPER_ADMIN)


def is_admin(user) -> bool:
    """Check if the user is an active admin, staff, or super admin."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    return bool(
        user.is_superuser
        or user.is_staff
        or user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)
    )


def is_manager(user) -> bool:
    """Check if the user is a manager (or has higher admin privileges)."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    return bool(
        user.role == UserRole.MANAGER
        or is_admin(user)
    )


def is_teacher(user) -> bool:
    """Check if the user is an active teacher (or admin)."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    return bool(
        user.role == UserRole.TEACHER
        or hasattr(user, "teacher_profile")
        or is_admin(user)
    )


def is_student(user) -> bool:
    """Check if the user is an active student."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    return bool(
        user.role == UserRole.STUDENT
        or hasattr(user, "student_profile")
    )


def has_role(user, *roles) -> bool:
    """Check if user has any of the specified roles or is a superuser."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    return user.role in roles


def check_role(user, *roles, error_message: str = "You do not have permission to perform this action."):
    """
    Raise PermissionDenied if user does not possess any of the allowed roles.
    Useful for inline controller/view checks.
    """
    if not has_role(user, *roles):
        raise PermissionDenied(error_message)


def check_admin(user, error_message: str = "Admin access required."):
    """Raise PermissionDenied if user is not an admin or staff."""
    if not is_admin(user):
        raise PermissionDenied(error_message)


# ==============================================================================
# DRF Permission Classes for Roles
# ==============================================================================

class IsSuperAdmin(BasePermission):
    """Allows access only to Super Admins."""
    message = "Super Admin access required."

    def has_permission(self, request, view):
        return is_super_admin(request.user)


class IsAdmin(BasePermission):
    """Allows access to Admins, Staff, or Super Admins."""
    message = "Admin access required."

    def has_permission(self, request, view):
        return is_admin(request.user)


class IsManager(BasePermission):
    """Allows access to Managers, Admins, or Super Admins."""
    message = "Manager access required."

    def has_permission(self, request, view):
        return is_manager(request.user)


class IsTeacher(BasePermission):
    """Allows access to active Teachers (and Admins)."""
    message = "Teacher access required."

    def has_permission(self, request, view):
        return is_teacher(request.user)


class IsStudent(BasePermission):
    """Allows access to active Students (and Super Admins)."""
    message = "Student access required."

    def has_permission(self, request, view):
        return is_student(request.user)


class IsAdminOrManager(BasePermission):
    """Allows access to Admins or Managers."""
    message = "Admin or Manager access required."

    def has_permission(self, request, view):
        return bool(is_admin(request.user) or is_manager(request.user))


class IsAdminOrTeacher(BasePermission):
    """Allows access to Admins or Teachers."""
    message = "Admin or Teacher access required."

    def has_permission(self, request, view):
        return bool(is_admin(request.user) or is_teacher(request.user))


class IsAdminOrReadOnly(BasePermission):
    """
    Allows read-only access for safe HTTP methods (GET, HEAD, OPTIONS)
    and restricts write/modify access to Admins only.
    """
    message = "Admin access required to modify this resource."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return is_admin(request.user)


class IsTeacherOrReadOnly(BasePermission):
    """Allows read access for safe HTTP methods, but write access only to teachers/admins."""
    message = "Teacher access required to perform this action."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return is_teacher(request.user)


class IsOwnerOrAdmin(BasePermission):
    """
    Object-level permission:
    Allows access if the object belongs to the requesting user (`obj.user == user`
    or `obj == user`), or if the user is an admin.
    """
    message = "You must be the owner of this resource or an administrator."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        user = request.user
        if is_admin(user):
            return True

        if obj == user:
            return True

        obj_user = getattr(obj, "user", None)
        if obj_user == user:
            return True

        teacher_profile = getattr(obj, "teacher", None)
        if teacher_profile and getattr(teacher_profile, "user", None) == user:
            return True

        return False


def role_required(*allowed_roles):
    """
    Factory to dynamically generate a DRF permission class for specified roles.
    Example:
        permission_classes = [role_required(UserRole.ADMIN, UserRole.MANAGER)]
    """
    class DynamicRolePermission(BasePermission):
        message = f"Access restricted. Required roles: {', '.join(str(r) for r in allowed_roles)}."

        def has_permission(self, request, view):
            return has_role(request.user, *allowed_roles)

    return DynamicRolePermission
