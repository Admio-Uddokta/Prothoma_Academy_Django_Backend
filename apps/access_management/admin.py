from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.access_management.models import SystemPermission, UserSystemPermission, ManagerProfile


@admin.register(ManagerProfile)
class ManagerProfileAdmin(ModelAdmin):
    list_display = ("full_name", "user", "phone_number", "created_at")
    search_fields = ("full_name", "user__email", "phone_number")
    ordering = ("-created_at",)


@admin.register(SystemPermission)
class SystemPermissionAdmin(ModelAdmin):
    list_display = ("name", "codename", "resource_name", "created_at")
    list_filter = ("resource_name",)
    search_fields = ("name", "codename", "resource_name")
    ordering = ("resource_name", "codename")


@admin.register(UserSystemPermission)
class UserSystemPermissionAdmin(ModelAdmin):
    list_display = ("user", "permission", "granted_by", "granted_at")
    list_filter = ("permission__resource_name",)
    search_fields = (
        "user__email",
        "user__student_profile__full_name",
        "user__teacher_profile__full_name",
        "permission__codename",
        "permission__name",
    )
    readonly_fields = ("granted_at",)
    ordering = ("-granted_at",)
