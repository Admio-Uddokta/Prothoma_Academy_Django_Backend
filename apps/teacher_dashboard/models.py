from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.authentication.models import UserRole


class TeacherProfileManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().select_related("user").prefetch_related("assigned_categories")

    def teachers(self):
        return self.get_queryset().filter(user__role=UserRole.TEACHER)


class TeacherProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="teacher_profile",
    )
    full_name = models.CharField(max_length=255, blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    bio = models.TextField(blank=True)
    institution = models.CharField(max_length=255, blank=True)
    designation = models.CharField(max_length=255, blank=True)
    preferred_level = models.CharField(max_length=100, blank=True)
    preferred_group = models.CharField(max_length=100, blank=True)
    profile_picture = models.ImageField(upload_to="profile_pictures/", blank=True, null=True)
    address = models.TextField(blank=True, default="")
    quote = models.TextField(blank=True, default="")
    teacher_qualification = models.CharField(max_length=180, blank=True, default="")
    teacher_institution = models.CharField(max_length=180, blank=True, default="")
    teacher_subject = models.JSONField(default=list, blank=True)
    teacher_experience_years = models.PositiveSmallIntegerField(blank=True, null=True)
    assigned_categories = models.ManyToManyField(
        "courses.Category",
        related_name="assigned_teachers",
        blank=True,
    )
    is_published = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TeacherProfileManager()

    def __str__(self):
        return f"{self.user.email} (Teacher Profile)"

    def save(self, *args, **kwargs):
        if not self.full_name and self.user:
            self.full_name = self.user.get_full_name()
        if not self.phone_number and self.user:
            self.phone_number = self.user.phone_number or ""
        if self.teacher_institution:
            self.institution = self.teacher_institution
        elif self.institution:
            self.teacher_institution = self.institution
        if self.teacher_qualification:
            self.designation = self.teacher_qualification
        elif self.designation:
            self.teacher_qualification = self.designation
        super().save(*args, **kwargs)


class TeacherAccessManager(models.Manager):
    def grants_for_teacher(self, teacher_user):
        return self.filter(teacher=teacher_user).select_related("grantee")

    def teachers_for_grantee(self, grantee_user):
        return self.filter(grantee=grantee_user).select_related("teacher")

    def has_access(self, grantee_user, teacher_user):
        if grantee_user.role == UserRole.SUPER_ADMIN:
            return True
        if grantee_user == teacher_user:
            return True
        return self.filter(grantee=grantee_user, teacher=teacher_user).exists()


class TeacherAccess(models.Model):
    """Explicit access grant permitting a Manager or Admin to act on behalf of a Teacher.

    Role Constraints:
    - Grantee MUST be `admin` or `manager`.
    - Teacher MUST be `teacher`.
    - If grantee is `manager`: can have at most ONE active grant (one teacher per manager).
    - If grantee is `admin`: can have multiple grants (assigned to multiple teachers).
    - Super admins bypass this table entirely (implicit global access).
    """

    grantee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="teacher_accesses",
        help_text="The manager or admin user receiving access to the teacher's data.",
    )
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="assigned_managers",
        help_text="The teacher whose data the grantee can manage.",
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="delegated_teacher_accesses",
        help_text="The user (teacher or superadmin) who created this grant.",
    )
    can_manage_courses = models.BooleanField(default=True)
    can_manage_payments = models.BooleanField(default=True)
    can_manage_students = models.BooleanField(default=True)
    can_view_analytics = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TeacherAccessManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["grantee", "teacher"], name="uniq_teacher_access_grant"),
        ]

    def clean(self):
        if self.grantee.role not in (UserRole.ADMIN, UserRole.MANAGER):
            raise ValidationError("Only Admin or Manager users can receive a teacher access grant.")
        if self.grantee.role == UserRole.MANAGER:
            already_has_grant = TeacherAccess.objects.filter(grantee=self.grantee).exclude(pk=self.pk).exists()
            if already_has_grant:
                raise ValidationError("A Manager can only ever be assigned to one Teacher.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
