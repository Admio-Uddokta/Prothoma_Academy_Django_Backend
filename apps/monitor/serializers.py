from django.utils import timezone
from rest_framework import serializers

from apps.monitor.models import ActivityLog


class ActivityLogSerializer(serializers.ModelSerializer):
    """
    Serializer for platform ActivityLog
    (Figma: MONITOR -> Activity Log #1213:2676 / #849:6558).
    """
    actor_name = serializers.SerializerMethodField()
    actor_email = serializers.SerializerMethodField()
    actor_avatar = serializers.SerializerMethodField()
    actor_role_display = serializers.SerializerMethodField()
    relative_day = serializers.SerializerMethodField()
    formatted_date_time = serializers.SerializerMethodField()

    class Meta:
        model = ActivityLog
        fields = (
            "id",
            "actor",
            "actor_name",
            "actor_email",
            "actor_avatar",
            "actor_role",
            "actor_role_display",
            "category",
            "title",
            "subtitle",
            "action",
            "resource",
            "description",
            "details",
            "ip_address",
            "relative_day",
            "formatted_date_time",
            "created_at",
        )

    def get_actor_name(self, obj):
        request = self.context.get("request")
        if request and getattr(request, "user", None) and request.user.is_authenticated:
            if obj.actor_id and obj.actor_id == request.user.id:
                return "You"
        if not obj.actor:
            return "System"
        return obj.actor.get_full_name() or obj.actor.email or f"User #{obj.actor.id}"

    def get_actor_email(self, obj):
        return obj.actor.email if obj.actor else ""

    def get_actor_avatar(self, obj):
        if not obj.actor:
            return None
        profile = getattr(obj.actor, "profile", None)
        if profile and hasattr(profile, "profile_picture") and profile.profile_picture:
            request = self.context.get("request")
            try:
                if request:
                    return request.build_absolute_uri(profile.profile_picture.url)
                return profile.profile_picture.url
            except Exception:
                return None
        return None

    def get_actor_role_display(self, obj):
        role_map = {
            "student": "Student",
            "teacher": "Teacher",
            "manager": "Manager",
            "admin": "Admin",
            "super_admin": "Super Admin",
            "system": "System",
        }
        role_key = (obj.actor_role or (getattr(obj.actor, "role", "") if obj.actor else "")).lower()
        return role_map.get(role_key, role_key.replace("_", " ").title() if role_key else "Student")

    def get_relative_day(self, obj):
        if not obj.created_at:
            return ""
        local_created = timezone.localtime(obj.created_at)
        today = timezone.localdate()
        diff_days = (today - local_created.date()).days
        if diff_days == 0:
            return "Today"
        elif diff_days == 1:
            return "Yesterday"
        return local_created.strftime("%d %b, %Y")

    def get_formatted_date_time(self, obj):
        if not obj.created_at:
            return ""
        local_created = timezone.localtime(obj.created_at)
        # Matches Figma format: "11 Nov, 2026, 07:47 PM"
        return local_created.strftime("%d %b, %Y, %I:%M %p")



