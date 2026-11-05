from django import forms
from django.contrib import admin
from apps.authentication.models import UserRole
from apps.courses.models import Category
from unfold.admin import ModelAdmin
from .models import TeacherProfile


class TeacherProfileForm(forms.ModelForm):
    class Meta:
        model = TeacherProfile
        fields = (
            "user",
            "full_name",
            "phone_number",
            "profile_picture",
            "bio",
            "institution",
            "designation",
            "preferred_level",
            "preferred_group",
            "is_active",
            "assigned_categories",
        )
        widgets = {
            "institution": forms.TextInput(attrs={"class": "w-full"}),
            "designation": forms.TextInput(attrs={"class": "w-full"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_categories"].queryset = Category.objects.order_by("name")

    def clean(self):
        cleaned = super().clean()
        user = cleaned.get("user") or getattr(self.instance, "user", None)
        if user and user.role != UserRole.TEACHER:
            self.add_error(None, "This profile's user is not a teacher.")
        return cleaned


@admin.register(TeacherProfile)
class TeacherProfileAdmin(ModelAdmin):
    form = TeacherProfileForm
    list_display = ("user", "full_name", "institution", "designation", "category_total", "assigned_category_list")
    search_fields = ("user__email", "full_name", "institution", "designation")
    list_filter = ("is_active", "assigned_categories")
    autocomplete_fields = ("user", "assigned_categories")

    fieldsets = (
        ("Teacher", {"fields": ("user", "full_name", "phone_number", "profile_picture", "bio", "is_active")}),
        ("Professional Info", {"fields": ("institution", "designation", "preferred_level", "preferred_group")}),
        ("Access", {"fields": ("assigned_categories",)}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("user").prefetch_related("assigned_categories")

    @admin.display(description="Categories")
    def category_total(self, obj):
        return obj.assigned_categories.count()

    @admin.display(description="Assigned categories")
    def assigned_category_list(self, obj):
        categories = list(obj.assigned_categories.order_by("name").values_list("name", flat=True))
        return ", ".join(categories) if categories else "—"
