from django.contrib import admin
from apps.reviews.models import Review
from unfold.admin import ModelAdmin


@admin.register(Review)
class ReviewAdmin(ModelAdmin):
    list_display = ("name", "institute", "academic_class", "created_at")
    list_filter = ("academic_class", "created_at")
    search_fields = ("name", "institute", "academic_class", "academic_group")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    ordering = ("-created_at",)

