from django.db import models
from django.conf import settings
from django.utils import timezone
from apps.authentication.models import UserRole


class StudentProfileManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().select_related("user")

    def students(self):
        return self.get_queryset().filter(user__role=UserRole.STUDENT)


class StudentProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    profile_picture = models.ImageField(upload_to="profile_pictures/", blank=True, null=True)
    full_name = models.CharField(max_length=160, blank=True, default="")
    phone_number = models.CharField(max_length=20, blank=True, default="")
    address = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    student_institution = models.CharField(max_length=180, blank=True, null=True, default="")
    student_level = models.CharField(max_length=80, blank=True, null=True, default="")
    student_group = models.CharField(max_length=80, blank=True, null=True, default="")

    objects = StudentProfileManager()

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Student profile"
        verbose_name_plural = "Student profiles"

    @property
    def role(self):
        return UserRole.STUDENT

    @property
    def avatar(self):
        return self.profile_picture

    @property
    def institution(self):
        return self.student_institution

    @property
    def class_level(self):
        return self.student_level

    @property
    def academic_group(self):
        return self.student_group

    @property
    def group(self):
        return self.student_group

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        if self.user_id:
            user = self.user
            updated_fields = []

            if is_new:
                if not self.full_name and getattr(user, "_initial_full_name", ""):
                    self.full_name = getattr(user, "_initial_full_name", "")
                if not self.phone_number and user.phone_number:
                    self.phone_number = user.phone_number

            if self.phone_number != user.phone_number:
                user.phone_number = self.phone_number
                updated_fields.append("phone_number")

            if is_new and user.role not in [
                UserRole.SUPER_ADMIN,
                UserRole.ADMIN,
                UserRole.MANAGER,
                UserRole.TEACHER,
            ]:
                if user.role != UserRole.STUDENT:
                    user.role = UserRole.STUDENT
                    updated_fields.append("role")

            if updated_fields:
                user.save(update_fields=updated_fields)
        super().save(*args, **kwargs)


class StudentDeviceSession(models.Model):
    DEVICE_TYPE_CHOICES = (
        ("desktop", "Desktop / Laptop"),
        ("mobile", "Mobile"),
        ("tablet", "Tablet"),
        ("unknown", "Unknown"),
    )

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_device_sessions")
    jti = models.CharField(max_length=64, unique=True, db_index=True)
    device_name = models.CharField(max_length=150, blank=True, default="", help_text="e.g. Chrome on Windows / iPhone 14")
    device_type = models.CharField(max_length=20, choices=DEVICE_TYPE_CHOICES, default="unknown")
    user_agent = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=50, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "is_active"]),
            models.Index(fields=["user", "expires_at"]),
        ]

    def __str__(self):
        status = "Active" if self.is_active else "Logged Out"
        return f"{self.user.email} - {self.device_name or 'Device'} ({status})"


class ProgressStatus(models.TextChoices):
    NOT_STARTED = "not_started", "Not started"
    IN_PROGRESS = "in_progress", "In progress"
    COMPLETED = "completed", "Completed"


class CourseProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_progress")
    course = models.ForeignKey("courses.Course", on_delete=models.CASCADE, related_name="student_progress")
    status = models.CharField(max_length=20, choices=ProgressStatus.choices, default=ProgressStatus.NOT_STARTED)
    progress_percent = models.PositiveSmallIntegerField(default=0)
    last_lesson = models.ForeignKey("lessons.Lesson", on_delete=models.SET_NULL, null=True, blank=True, related_name="last_for_course_progress")
    last_video_lecture = models.ForeignKey("lessons.ModuleVideoLecture", on_delete=models.SET_NULL, null=True, blank=True, related_name="last_for_course_progress")
    last_accessed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "course"], name="uniq_student_course_progress")]
        indexes = [models.Index(fields=["user", "status", "last_accessed_at"])]


class LessonProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_progress")
    lesson = models.ForeignKey("lessons.Lesson", on_delete=models.CASCADE, related_name="student_progress")
    status = models.CharField(max_length=20, choices=ProgressStatus.choices, default=ProgressStatus.NOT_STARTED)
    progress_percent = models.PositiveSmallIntegerField(default=0)
    last_position_seconds = models.PositiveIntegerField(default=0)
    last_viewed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "lesson"], name="uniq_student_lesson_progress")]
        indexes = [models.Index(fields=["user", "status", "last_viewed_at"])]


class ModuleVideoProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="module_video_progress")
    video_lecture = models.ForeignKey("lessons.ModuleVideoLecture", on_delete=models.CASCADE, related_name="student_progress")
    status = models.CharField(max_length=20, choices=ProgressStatus.choices, default=ProgressStatus.NOT_STARTED)
    progress_percent = models.PositiveSmallIntegerField(default=0)
    watched_seconds = models.PositiveIntegerField(default=0)
    last_viewed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "video_lecture"], name="uniq_student_module_video_progress")]
        indexes = [models.Index(fields=["user", "status", "last_viewed_at"])]


class DailyLearningActivity(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="daily_learning_activity")
    activity_date = models.DateField(default=timezone.localdate)
    study_seconds = models.PositiveIntegerField(default=0)
    lessons_completed = models.PositiveIntegerField(default=0)
    videos_completed = models.PositiveIntegerField(default=0)
    mcqs_attempted = models.PositiveIntegerField(default=0)
    cqs_submitted = models.PositiveIntegerField(default=0)
    points_earned = models.IntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "activity_date"], name="uniq_student_daily_activity")]
        indexes = [models.Index(fields=["user", "activity_date"])]


class PointTransaction(models.Model):
    class ActivityType(models.TextChoices):
        LESSON_COMPLETED = "lesson_completed", "Lesson completed"
        VIDEO_COMPLETED = "video_completed", "Video completed"
        MCQ_ATTEMPTED = "mcq_attempted", "MCQ attempted"
        CQ_SUBMITTED = "cq_submitted", "CQ submitted"
        RETAKE_ATTEMPTED = "retake_attempted", "MCQ/CQ retake attempted"
        COURSE_COMPLETED = "course_completed", "Course completed"
        DAILY_LOGIN = "daily_login", "Daily login"
        LOGIN_STREAK_BONUS = "login_streak_bonus", "Seven-day login streak bonus"
        LOGIN_STREAK_PENALTY = "login_streak_penalty", "Missed login streak penalty"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="point_transactions")
    activity_type = models.CharField(max_length=30, choices=ActivityType.choices)
    source_key = models.CharField(max_length=100)
    points = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "source_key"], name="uniq_student_point_source")]
        indexes = [models.Index(fields=["user", "created_at"])]
