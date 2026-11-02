from django.contrib import admin
from unfold.admin import ModelAdmin
from apps.monitor.models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(ModelAdmin):
    list_display = (
        "created_at",
        "actor",
        "actor_role",
        "category",
        "title",
        "action",
        "resource",
        "ip_address",
    )
    list_filter = ("category", "actor_role", "resource", "action", "created_at")
    search_fields = (
        "actor__email",
        "actor_role",
        "title",
        "subtitle",
        "action",
        "resource",
        "description",
        "ip_address",
    )
    readonly_fields = (
        "actor",
        "actor_role",
        "category",
        "title",
        "subtitle",
        "action",
        "resource",
        "description",
        "details",
        "ip_address",
        "created_at",
    )
    ordering = ("-created_at",)
