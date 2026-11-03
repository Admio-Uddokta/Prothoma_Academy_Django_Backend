from django.contrib import admin
from apps.notifications.models import Announcement, Notification, NotificationPreference


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ("title", "send_to", "category", "created_by", "created_at")
    list_filter = ("send_to", "category", "created_at")
    search_fields = ("title", "description", "created_by__email")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("user", "title", "category", "notification_type", "is_read", "created_at")
    list_filter = ("category", "notification_type", "is_read", "created_at")
    search_fields = ("title", "message", "user__email")
    readonly_fields = ("created_at",)


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = ("user", "email_enabled", "push_enabled", "sms_enabled")
    search_fields = ("user__email",)

