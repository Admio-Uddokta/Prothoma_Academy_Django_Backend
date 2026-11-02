from django.db import models
from django.conf import settings


class ActivityLog(models.Model):
    """
    Unified Activity Log for platform monitoring & audit trail
    (Figma: MONITOR -> Activity Log #1213:2676 / #849:6558).
    Tracks actors across all roles (Student, Teacher, Manager, Admin, Super Admin),
    milestones, transactions, administrative actions, and contextual payloads.
    """
    class EventCategory(models.TextChoices):
        ACADEMIC = "academic", "Academic / Learning"       # Enrollment, Module Complete, Streak
        PAYMENT = "payment", "Payment / Finance"           # bKash submitted, Payment approved
        CONTENT = "content", "Content Management"          # Course published, Lesson uploaded
        SECURITY = "security", "Access & Security"         # Permission changed, Session revoked
        USER = "user", "User Lifecycle"                   # Teacher applied, New signup
        OPERATIONS = "operations", "Operations"            # General operational actions

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    actor_role = models.CharField(
        max_length=40,
        blank=True,
        default="",
        db_index=True,
        help_text="Role of the actor at the time of activity (student, teacher, manager, admin, super_admin, system)",
    )
    category = models.CharField(
        max_length=40,
        choices=EventCategory.choices,
        default=EventCategory.OPERATIONS,
        db_index=True,
        help_text="Broad functional category for filtering and reporting",
    )
    title = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Primary event title, e.g. 'Enrolled in HSC Physics', 'Submitted a bKash payment'",
    )
    subtitle = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Secondary descriptive context, e.g. 'Course enrollment', 'Amount · ৳1,299'",
    )
    action = models.CharField(
        max_length=120,
        db_index=True,
        help_text="Action key, e.g., 'permission.updated', 'payment.approved', 'user.created'",
    )
    resource = models.CharField(
        max_length=80,
        db_index=True,
        help_text="Resource name, e.g., 'Roles & Permissions', 'Payments', 'Enrollments', 'Users'",
    )
    description = models.TextField(
        blank=True,
        default="",
        help_text="Human-readable description of the action taken",
    )
    details = models.JSONField(
        default=dict,
        blank=True,
        help_text="Structured metadata, diff, or payload",
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Activity Log"
        verbose_name_plural = "Activity Logs"
        indexes = [
            models.Index(fields=["actor", "-created_at"]),
            models.Index(fields=["actor_role", "-created_at"]),
            models.Index(fields=["category", "-created_at"]),
            models.Index(fields=["resource", "-created_at"]),
            models.Index(fields=["action", "-created_at"]),
            models.Index(fields=["created_at"]),
        ]

    def save(self, *args, **kwargs):
        # Auto-populate actor_role from actor if blank
        if not self.actor_role and self.actor:
            self.actor_role = getattr(self.actor, "role", "") or "system"
        elif not self.actor_role and not self.actor:
            self.actor_role = "system"

        # Auto-populate title if blank
        if not self.title:
            self.title = self.description or f"{self.action} on {self.resource}"

        super().save(*args, **kwargs)

    def __str__(self):
        actor_name = self.actor.get_full_name() or self.actor.email if self.actor else "System"
        role_label = f" ({self.actor_role})" if self.actor_role else ""
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {actor_name}{role_label} -> {self.title or self.action}"

