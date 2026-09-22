from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.authentication.models import UserRole


class TeacherProfileManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().select_related("user").prefetch_related("assigned_categories").filter(user__role=UserRole.TEACHER)


class TeacherProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="teacher_profile",
    )
    profile_picture = models.ImageField(upload_to="profile_pictures/", blank=True, null=True)
    full_name = models.CharField(max_length=160, blank=True, default="")
    phone_number = models.CharField(max_length=20, blank=True, default="")
    address = models.TextField(blank=True, default="")
    bio = models.TextField(blank=True, default="")
    quote = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    teacher_qualification = models.CharField(max_length=180, blank=True, default="")
    teacher_institution = models.CharField(max_length=180, blank=True, default="")
    teacher_subject = models.JSONField(
        default=list,
        blank=True,
        help_text="A list of subjects taught by this teacher.",
    )
    teacher_experience_years = models.PositiveSmallIntegerField(blank=True, null=True)
    assigned_categories = models.ManyToManyField(
        "courses.Category",
        blank=True,
        related_name="assigned_teachers",
        help_text="Categories that this teacher is allowed to manage.",
    )

    objects = TeacherProfileManager()

    class Meta:
        ordering = ["user__email"]
        verbose_name = "Teacher profile"
        verbose_name_plural = "Teacher profiles"

    @property
    def role(self):
        return UserRole.TEACHER

    def save(self, *args, **kwargs):
        if self.user_id and self.user.role != UserRole.TEACHER:
            self.user.role = UserRole.TEACHER
            self.user.save(update_fields=["role"])
        super().save(*args, **kwargs)

    @property
    def assigned_subcategories(self):
        if not self.pk:
            from apps.courses.models import Subcategory
            return Subcategory.objects.none()
        from apps.courses.models import Subcategory
        return Subcategory.objects.filter(category__in=self.assigned_categories.all()).select_related("category")


class TeacherAccess(models.Model):
    """Access grant used by admin and manager users without changing teacher APIs."""

    grantee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="teacher_accesses",
    )
    teacher = models.ForeignKey(
        TeacherProfile,
        on_delete=models.CASCADE,
        related_name="access_grants",
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_teacher_accesses",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["grantee", "teacher"], name="uniq_teacher_access_grant"),
        ]

    def clean(self):
        from apps.authentication.models import UserRole

        if self.grantee.role not in (UserRole.ADMIN, UserRole.MANAGER):
            raise ValidationError("Only Admin or Manager users can receive a teacher access grant.")
        if self.grantee.role == UserRole.MANAGER:
            already_has_grant = TeacherAccess.objects.filter(grantee=self.grantee).exclude(pk=self.pk).exists()
            if already_has_grant:
                raise ValidationError("A Manager can only ever be assigned to one Teacher.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
