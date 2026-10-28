from django.db import models
from django.conf import settings
from django.core.cache import cache


class PermissionModule(models.TextChoices):
    COURSE = "course", "Course Management"
    LESSON = "lesson", "Lesson Management"
    PAYMENT = "payment", "Payment & Enrollment"
    USER_MGMT = "user_mgmt", "User & Teacher Management"
    MCQ = "mcq", "MCQs & Exams"
    NOTIFICATION = "notification", "Notifications"
    SUPPORT = "support", "Support & Tickets"
    ANALYTICS = "analytics", "Reports & Analytics"
    REVIEW = "review", "Reviews & Ratings"
    POLICY = "policy", "Terms & Policies"
    SYSTEM = "system", "System & Configuration"


class ActionType(models.TextChoices):
    VIEW = "view", "View"
    ADD = "add", "Add"
    EDIT = "edit", "Edit"
    DELETE = "delete", "Delete"
    PUBLISH = "publish", "Publish"
    OTHER = "other", "Other"


class SystemPermission(models.Model):
    """
    Granular permission with unique codename (e.g., 'category.view', 'course.edit', 'payment.delete').
    Assigned to users by superadmins via the Roles & Permissions Matrix.
    """
    name = models.CharField(max_length=150, help_text="Human-readable name, e.g., 'Edit Categories'")
    codename = models.CharField(
        max_length=100,
        unique=True,
        db_index=True,
        help_text="Unique slug/identifier, e.g., 'category.edit'",
    )
    module = models.CharField(
        max_length=50,
        choices=PermissionModule.choices,
        default=PermissionModule.SYSTEM,
        db_index=True,
    )
    resource_slug = models.CharField(
        max_length=60,
        blank=True,
        default="",
        db_index=True,
        help_text="Figma Resource slug, e.g., 'category', 'course', 'payment'",
    )
    resource_name = models.CharField(
        max_length=80,
        blank=True,
        default="",
        help_text="Figma Resource display name, e.g., 'Categories', 'Course', 'Payments'",
    )
    action_type = models.CharField(
        max_length=20,
        choices=ActionType.choices,
        default=ActionType.VIEW,
        db_index=True,
    )
    description = models.TextField(blank=True, default="", help_text="Detailed description of what this allows.")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["module", "resource_name", "action_type", "codename"]
        verbose_name = "System Permission"
        verbose_name_plural = "System Permissions"

    def __str__(self):
        return f"{self.resource_name or self.get_module_display()} [{self.action_type.upper()}] -> {self.codename}"

    def clean(self):
        if self.codename:
            self.codename = self.codename.strip().lower()


class UserSystemPermission(models.Model):
    """
    Explicit assignment of a SystemPermission to a User.
    Maintains audit metadata (who granted it and when).
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="user_system_permissions",
    )
    permission = models.ForeignKey(
        SystemPermission,
        on_delete=models.CASCADE,
        related_name="permission_assignments",
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_system_permissions",
    )
    granted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "permission")
        indexes = [
            models.Index(fields=["user", "permission"]),
        ]
        verbose_name = "User System Permission"
        verbose_name_plural = "User System Permissions"

    def __str__(self):
        return f"{self.user} -> {self.permission.codename}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.clear_cache()

    def delete(self, *args, **kwargs):
        user_id = self.user_id
        super().delete(*args, **kwargs)
        cache.delete(f"system_perms:user:{user_id}")

    def clear_cache(self):
        cache.delete(f"system_perms:user:{self.user_id}")


class RoleSystemPermission(models.Model):
    """
    Default permission presets for platform roles (Super Admin, Admin, Teacher, Manager).
    Can be dynamically modified via the 'Modify Default Permission' screen (Figma #960:14016).
    """
    role = models.CharField(max_length=20, db_index=True)
    permission = models.ForeignKey(
        SystemPermission,
        on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_role_permissions",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("role", "permission")
        indexes = [
            models.Index(fields=["role", "permission"]),
        ]
        verbose_name = "Role System Permission"
        verbose_name_plural = "Role System Permissions"

    def __str__(self):
        return f"{self.role} -> {self.permission.codename}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        cache.delete(f"system_perms:role:{self.role}")

    def delete(self, *args, **kwargs):
        role = self.role
        super().delete(*args, **kwargs)
        cache.delete(f"system_perms:role:{role}")


class AdminActivityLog(models.Model):
    """
    Audit log of administrative actions (Figma: Access Management -> Activity log).
    Tracks actor, action, resource, IP, and payload/context.
    """
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_activity_logs",
    )
    action = models.CharField(
        max_length=120,
        help_text="Action key, e.g., 'permission.updated', 'payment.approved', 'user.created'",
    )
    resource = models.CharField(
        max_length=80,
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
        verbose_name = "Admin Activity Log"
        verbose_name_plural = "Admin Activity Logs"
        indexes = [
            models.Index(fields=["actor", "-created_at"]),
            models.Index(fields=["resource", "-created_at"]),
            models.Index(fields=["action", "-created_at"]),
        ]

    def __str__(self):
        actor_name = self.actor.get_full_name() or self.actor.email if self.actor else "System"
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {actor_name} -> {self.action} on {self.resource}"


class ManagerProfile(models.Model):
    """
    Profile for Manager users (Figma: Access Management -> Manager perspective).
    Stores profile avatar, phone number, and name specifically for managers.
    """
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="manager_profile",
    )
    profile_picture = models.ImageField(upload_to="profile_pictures/", blank=True, null=True)
    full_name = models.CharField(max_length=160, blank=True, default="")
    phone_number = models.CharField(max_length=20, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Manager Profile"
        verbose_name_plural = "Manager Profiles"

    def __str__(self):
        return f"Manager: {self.full_name or self.user.email}"

