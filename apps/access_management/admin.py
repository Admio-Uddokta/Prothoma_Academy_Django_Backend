from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.access_management.models import AdminActivityLog, SystemPermission, UserSystemPermission, ManagerProfile


@admin.register(ManagerProfile)
class ManagerProfileAdmin(ModelAdmin):
    list_display = ("full_name", "user", "phone_number", "created_at")
    search_fields = ("full_name", "user__email", "phone_number")
    ordering = ("-created_at",)


@admin.register(SystemPermission)
class SystemPermissionAdmin(ModelAdmin):
    list_display = ("name", "codename", "resource_name", "action_type", "module", "is_active")
    list_filter = ("module", "action_type", "is_active")
    search_fields = ("name", "codename", "resource_name", "description")
    ordering = ("module", "resource_name", "action_type")


@admin.register(UserSystemPermission)
class UserSystemPermissionAdmin(ModelAdmin):
    list_display = ("user", "permission", "granted_by", "granted_at")
    list_filter = ("permission__module", "granted_at")
    search_fields = (
        "user__email",
        "user__phone_number",
        "user__student_profile__full_name",
        "user__teacher_profile__full_name",
        "permission__name",
        "permission__codename",
    )
    autocomplete_fields = ("user", "permission", "granted_by")
    ordering = ("-granted_at",)


@admin.register(AdminActivityLog)
class AdminActivityLogAdmin(ModelAdmin):
    list_display = ("created_at", "actor", "action", "resource", "ip_address")
    list_filter = ("resource", "action", "created_at")
    search_fields = (
        "actor__email",
        "actor__student_profile__full_name",
        "actor__teacher_profile__full_name",
        "action",
        "resource",
        "description",
        "ip_address",
    )
    readonly_fields = ("actor", "action", "resource", "description", "details", "ip_address", "created_at")
    ordering = ("-created_at",)
