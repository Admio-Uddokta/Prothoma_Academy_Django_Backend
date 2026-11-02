from django.contrib import admin
from unfold.admin import ModelAdmin
from apps.operations.models import ApprovalRequest


@admin.register(ApprovalRequest)
class ApprovalRequestAdmin(ModelAdmin):
    list_display = (
        "id",
        "title",
        "request_type",
        "category_name",
        "course_name",
        "submitted_by",
        "reviewer",
        "reviewer_role",
        "status",
        "submitted_at",
    )
    list_filter = (
        "status",
        "request_type",
        "reviewer_role",
        "submitted_at",
    )
    search_fields = (
        "title",
        "subtitle",
        "course_name",
        "category_name",
        "submitted_by__email",
        "submitted_by__phone_number",
        "reviewer__email",
        "rejection_reason",
    )
    readonly_fields = (
        "submitted_at",
        "reviewed_at",
        "reviewed_by",
    )
    ordering = ("-submitted_at",)
