from unfold.admin import ModelAdmin
from django.contrib import admin
from .models import SupportTicket


@admin.register(SupportTicket)
class SupportTicketAdmin(ModelAdmin):
    list_display = (
        "id",
        "user",
        "problem_type",
        "status",
        "created_at",
        "updated_at",
    )
    list_filter = ("status",)
    search_fields = ("user__email", "email", "problem_type", "detailed_description")
    readonly_fields = ("created_at", "updated_at")
