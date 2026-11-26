from django import forms
from django.contrib import admin, messages
from django.db.models import Q
from django.utils import timezone
from unfold.admin import ModelAdmin

from apps.authentication.models import UserRole
from .models import StudentDeviceSession, StudentProfile


class StudentProfileForm(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = (
            "user",
            "full_name",
            "phone_number",
            "profile_picture",
            "student_institution",
            "student_level",
            "student_group",
        )
        widgets = {
            "student_institution": forms.TextInput(attrs={"class": "w-full"}),
            "student_level": forms.TextInput(attrs={"class": "w-full"}),
            "student_group": forms.TextInput(attrs={"class": "w-full"}),
        }

    def clean(self):
        cleaned = super().clean()
        if self.instance and self.instance.pk and self.instance.role != UserRole.STUDENT:
            self.add_error(None, "This profile is not a student profile.")
        return cleaned


@admin.register(StudentProfile)
class StudentProfileAdmin(ModelAdmin):
    form = StudentProfileForm
    list_display = ("user", "full_name", "student_institution", "student_level", "student_group")
    search_fields = ("user__email", "full_name", "student_institution", "student_level", "student_group")
    autocomplete_fields = ("user",)

    fieldsets = (
        ("Student", {"fields": ("user", "full_name", "phone_number", "profile_picture")}),
        ("Academic Info", {"fields": ("student_institution", "student_level", "student_group")}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("user")


class SessionStateFilter(admin.SimpleListFilter):
    title = "session state"
    parameter_name = "session_state"

    def lookups(self, request, model_admin):
        return (("active", "Active"), ("expired", "Expired / Inactive"))

    def queryset(self, request, queryset):
        now = timezone.now()
        if self.value() == "active":
            return queryset.filter(expires_at__gt=now, is_active=True)
        if self.value() == "expired":
            return queryset.filter(Q(expires_at__lte=now) | Q(is_active=False))
        return queryset


@admin.action(description="Remove expired sessions")
def remove_expired_sessions(modeladmin, request, queryset):
    removed, _ = queryset.filter(expires_at__lte=timezone.now()).delete()
    modeladmin.message_user(request, f"{removed} expired session record(s) removed.", level=messages.SUCCESS)


@admin.register(StudentDeviceSession)
class StudentDeviceSessionAdmin(ModelAdmin):
    list_display = ("id", "user", "device_name", "session_state", "ip_address", "created_at", "last_seen", "expires_at")
    list_filter = (SessionStateFilter, "device_type", "is_active", "created_at", "expires_at")
    search_fields = ("user__email", "user__student_profile__full_name", "jti", "ip_address", "device_name", "user_agent")
    autocomplete_fields = ("user",)
    actions = (remove_expired_sessions,)

    @admin.display(description="State")
    def session_state(self, obj):
        return "Active" if obj.is_active and obj.expires_at > timezone.now() else "Inactive"
