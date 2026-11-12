"""
apps/courses/permissions.py

Permission classes for Category and Subcategory operations.
Rules:
- Super Admin: can perform all operations (view, add, edit, delete).
- Admin: can perform operations if granted corresponding permissions
  (category.view/edit/delete, subcategory.view/edit/delete).
- Teacher: strictly prohibited from adding, editing, or deleting categories/subcategories.
  (Read-only SAFE_METHODS allowed for course creation/selection).
"""

from rest_framework.permissions import BasePermission, SAFE_METHODS
from apps.access_management.permissions import (
    is_super_admin,
    is_admin,
    is_manager,
    has_custom_permission,
)
from apps.authentication.models import UserRole


def is_pure_teacher(user) -> bool:
    """Check if the user is a teacher without super admin privileges."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if is_super_admin(user):
        return False
    return getattr(user, "role", "") == UserRole.TEACHER or hasattr(user, "teacher_profile")


class CategoryPermission(BasePermission):
    """
    Permission class for Category views.
    - Super admin: full access
    - Admin: requires specific category permissions
    - Teacher: read-only access (SAFE_METHODS); cannot add, edit, or delete
    """
    message = "You do not have permission to perform this action on categories."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False

        # 1. Super Admin has unrestricted access to everything
        if is_super_admin(user):
            return True

        # 2. Teachers cannot create, edit, or delete under any circumstances
        if is_pure_teacher(user):
            if request.method in SAFE_METHODS:
                return True
            self.message = "Teachers are not permitted to add, edit, or delete categories."
            return False

        # Managers are read-only for categories and are scoped to categories
        # owned by the teacher whose access they have been granted.
        if is_manager(user) and not is_admin(user):
            if request.method in SAFE_METHODS:
                from apps.teacher_dashboard.models import TeacherAccess

                if TeacherAccess.objects.filter(grantee=user).exists():
                    return True
                self.message = "Managers need an assigned teacher to view categories."
                return False
            self.message = "Managers are not permitted to add, edit, or delete categories."
            return False

        # 3. Admin / Staff with granular permissions
        if is_admin(user):
            if request.method in SAFE_METHODS:
                if has_custom_permission(user, "category.view"):
                    return True
                self.message = "You do not have permission to view categories [category.view required]."
                return False

            if request.method in ("POST", "PUT", "PATCH"):
                if has_custom_permission(user, "category.edit"):
                    return True
                self.message = "You do not have permission to create or edit categories [category.edit required]."
                return False

            if request.method == "DELETE":
                if has_custom_permission(user, "category.delete"):
                    return True
                self.message = "You do not have permission to delete categories [category.delete required]."
                return False

        self.message = "Admin access with appropriate permission required."
        return False


class SubcategoryPermission(BasePermission):
    """
    Permission class for Subcategory views.
    - Super admin: full access
    - Admin: requires specific subcategory permissions
    - Teacher: read-only access (SAFE_METHODS); cannot add, edit, or delete
    """
    message = "You do not have permission to perform this action on subcategories."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False

        # 1. Super Admin has unrestricted access to everything
        if is_super_admin(user):
            return True

        # 2. Teachers cannot create, edit, or delete under any circumstances
        if is_pure_teacher(user):
            if request.method in SAFE_METHODS:
                return True
            self.message = "Teachers are not permitted to add, edit, or delete subcategories."
            return False

        # 3. Admin / Staff with granular permissions
        if is_admin(user):
            if request.method in SAFE_METHODS:
                if has_custom_permission(user, "subcategory.view"):
                    return True
                self.message = "You do not have permission to view subcategories [subcategory.view required]."
                return False

            if request.method in ("POST", "PUT", "PATCH"):
                if has_custom_permission(user, "subcategory.edit"):
                    return True
                self.message = "You do not have permission to create or edit subcategories [subcategory.edit required]."
                return False

            if request.method == "DELETE":
                if has_custom_permission(user, "subcategory.delete"):
                    return True
                self.message = "You do not have permission to delete subcategories [subcategory.delete required]."
                return False

        self.message = "Admin access with appropriate permission required."
        return False

