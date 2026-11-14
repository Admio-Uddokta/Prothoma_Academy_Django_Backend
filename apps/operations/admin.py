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
        "status_badge",
        "submitted_at",
        "reviewed_at",
    )
    list_filter = (
        "status",
        "request_type",
        "reviewer_role",
        "category_name",
        "submitted_at",
        "reviewed_at",
    )
    search_fields = (
        "title",
        "subtitle",
        "course_name",
        "category_name",
        "submitted_by__email",
        "submitted_by__phone_number",
        "reviewer__email",
        "reviewed_by__email",
        "rejection_reason",
    )
    autocomplete_fields = ("submitted_by", "reviewer", "reviewed_by")
    readonly_fields = (
        "id",
        "request_type",
        "content_type",
        "object_id",
        "content_payload",
        "status",
        "submitted_at",
        "reviewed_at",
        "reviewed_by",
    )
    date_hierarchy = "submitted_at"
    ordering = ("-submitted_at",)
    list_select_related = ("submitted_by", "reviewer", "reviewed_by")
    list_per_page = 25

    fieldsets = (
        ("Request", {"fields": ("id", "title", "subtitle", "request_type", "category_name", "course_name")}),
        ("People", {"fields": ("submitted_by", "reviewer", "reviewer_role")}),
        ("Submitted content", {"fields": ("content_type", "object_id", "content_payload")}),
        ("Review decision", {"fields": ("status", "rejection_reason", "reviewed_by", "reviewed_at")}),
        ("Timestamps", {"fields": ("submitted_at",)}),
    )

    @admin.display(description="Status", ordering="status")
    def status_badge(self, obj):
        return obj.get_status_display()
