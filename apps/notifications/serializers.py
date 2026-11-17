from django.utils import timezone
from django.utils.timesince import timesince
from rest_framework import serializers

from apps.notifications.models import (
    Announcement,
    Notification,
    NotificationCategory,
    TargetAudience,
)


class AnnouncementDetailsSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True, default=None)
    created_by_role = serializers.CharField(source="created_by.get_role_display", read_only=True, default=None)
    created_by_profile_picture = serializers.SerializerMethodField()
    send_to_display = serializers.CharField(source="get_send_to_display", read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Announcement
        fields = (
            "id",
            "created_by",
            "created_by_name",
            "created_by_email",
            "created_by_role",
            "created_by_profile_picture",
            "send_to",
            "send_to_display",
            "category",
            "category_display",
            "title",
            "description",
            "created_at",
            "updated_at",
        )

    def get_created_by_name(self, obj):
        if not obj.created_by:
            return "System"
        return getattr(obj.created_by, "full_name", None) or getattr(obj.created_by, "email", "Admin")

    def get_created_by_profile_picture(self, obj):
        profile_picture = getattr(getattr(obj.created_by, "profile", None), "profile_picture", None)
        if not profile_picture:
            return None
        url = profile_picture.url
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class NotificationSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    time_ago = serializers.SerializerMethodField()
    announcement_id = serializers.IntegerField(source="announcement.id", read_only=True, default=None)
    announcement = AnnouncementDetailsSerializer(read_only=True)

    class Meta:
        model = Notification
        fields = (
            "id",
            "title",
            "message",
            "notification_type",
            "category",
            "category_display",
            "is_read",
            "announcement_id",
            "announcement",
            "time_ago",
            "created_at",
        )
        read_only_fields = fields

    def get_time_ago(self, obj):
        if not obj.created_at:
            return ""
        # Format as e.g. "2m ago", "1h ago", "2d ago"
        diff = timezone.now() - obj.created_at
        seconds = int(diff.total_seconds())
        if seconds < 60:
            return "just now"
        minutes = seconds // 60
        if minutes < 60:
            return f"{minutes}m ago"
        hours = minutes // 60
        if hours < 24:
            return f"{hours}h ago"
        days = hours // 24
        if days < 7:
            return f"{days}d ago"
        return obj.created_at.strftime("%b %d, %Y")


class AnnouncementSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True, default=None)
    created_by_role = serializers.CharField(source="created_by.get_role_display", read_only=True, default=None)
    created_by_profile_picture = serializers.SerializerMethodField()
    send_to_display = serializers.CharField(source="get_send_to_display", read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Announcement
        fields = (
            "id",
            "created_by",
            "created_by_name",
            "created_by_email",
            "created_by_role",
            "created_by_profile_picture",
            "send_to",
            "send_to_display",
            "category",
            "category_display",
            "title",
            "description",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_by", "created_at", "updated_at")

    def get_created_by_name(self, obj):
        if not obj.created_by:
            return "System"
        return getattr(obj.created_by, "full_name", None) or getattr(obj.created_by, "email", "Admin")

    def get_created_by_profile_picture(self, obj):
        profile_picture = getattr(getattr(obj.created_by, "profile", None), "profile_picture", None)
        if not profile_picture:
            return None
        url = profile_picture.url
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class AnnouncementCreateSerializer(serializers.ModelSerializer):
    send_to = serializers.ChoiceField(choices=TargetAudience.choices, default=TargetAudience.ALL)
    category = serializers.ChoiceField(choices=NotificationCategory.choices, default=NotificationCategory.GENERAL)

    class Meta:
        model = Announcement
        fields = ("id", "send_to", "category", "title", "description", "created_at")
        read_only_fields = ("id", "created_at")

    def validate_title(self, value):
        val = value.strip()
        if len(val) < 3:
            raise serializers.ValidationError("Title must be at least 3 characters long.")
        return val

    def validate_description(self, value):
        val = value.strip()
        if len(val) < 5:
            raise serializers.ValidationError("Description must be at least 5 characters long.")
        return val
