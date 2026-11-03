from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class TargetAudience(models.TextChoices):
    ALL = "all", "All Users"
    STUDENTS = "students", "Students"
    TEACHERS = "teachers", "Teachers"
    MANAGERS = "managers", "Managers"
    ADMINS = "admins", "Admins"


class NotificationCategory(models.TextChoices):
    PAYMENT = "payment", "Payment"
    SYSTEM = "system", "System"
    ACADEMIC = "academic", "Academic"
    COURSE = "course", "Course"
    ASSESSMENT = "assessment", "Assessment"
    CERTIFICATE = "certificate", "Certificate"
    ANNOUNCEMENT = "announcement", "Announcement"
    GENERAL = "general", "General"


class Announcement(models.Model):
    """
    Broadcast announcements created by Admin, Manager or Teacher.
    Corresponds to Figma frame: 'Create Announcement' (#1213:2313).
    """
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_announcements",
    )
    send_to = models.CharField(
        max_length=20,
        choices=TargetAudience.choices,
        default=TargetAudience.ALL,
        help_text="Target audience for the broadcast",
    )
    category = models.CharField(
        max_length=50,
        choices=NotificationCategory.choices,
        default=NotificationCategory.GENERAL,
        help_text="Category of announcement",
    )
    title = models.CharField(max_length=255)
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.category}] {self.title} ({self.get_send_to_display()})"


class Notification(models.Model):
    """
    Single unified notification model for all roles (Student, Teacher, Manager, Admin).
    Corresponds to Figma frame: 'Notifications' (#1259:2505).
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    title = models.CharField(max_length=255, default="Notification", blank=True, null=True)
    notification_type = models.CharField(max_length=40, default="system")
    category = models.CharField(
        max_length=50,
        choices=NotificationCategory.choices,
        default=NotificationCategory.SYSTEM,
        db_index=True,
    )
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    content_type = models.ForeignKey(ContentType, on_delete=models.SET_NULL, null=True, blank=True)
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    related_object = GenericForeignKey("content_type", "object_id")
    announcement = models.ForeignKey(
        Announcement,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
        help_text="Reference to announcement if created via broadcast",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "is_read", "created_at"]),
            models.Index(fields=["user", "category"]),
        ]

    def __str__(self):
        return f"{self.user} - {self.title} ({self.category})"


class NotificationPreference(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preferences",
    )
    email_enabled = models.BooleanField(default=True)
    push_enabled = models.BooleanField(default=True)
    sms_enabled = models.BooleanField(default=False)

    def __str__(self):
        return f"Preferences for {self.user}"
