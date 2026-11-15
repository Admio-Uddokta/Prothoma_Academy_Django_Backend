from django.db import models
from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType


class ApprovalRequest(models.Model):
    """
    Unified Polymorphic Approval Request model for Prothoma Academy
    (Figma: OPERATIONS -> Approvals #1066:14513 & #1066:15674).
    Only live request types are:
      - Teacher Profile (Teacher profile updates)
      - Teacher Signup (New teacher account approval)
      - Course
      - Bundle
      - Enrollment (Manual enrollment approval)
    """

    class RequestType(models.TextChoices):
        COURSE = "course", "Course"
        BUNDLE = "bundle", "Bundle"
        PROFILE = "profile", "Teacher Profile"
        MANUAL_ENROLLMENT = "manual_enrollment", "Enrollment"
        TEACHER_SIGNUP = "teacher_signup", "Teacher Signup"
        # Legacy types kept for backward compatibility with old rows
        MODULE = "module", "Module"
        LESSON = "lesson", "Lesson"
        MCQ = "mcq", "MCQ"
        CQ = "cq", "CQ"
        VIDEO = "video", "Video"

    class ApprovalStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    title = models.CharField(
        max_length=255,
        help_text="Primary title of the requested item (e.g., 'Chapter 2 — Organic Chemistry', 'Organic Chemistry: MCQ Set 1')",
    )
    subtitle = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Context subtitle (e.g., 'HSC Chemistry — Paper 2', 'Teacher profile')",
    )
    request_type = models.CharField(
        max_length=30,
        choices=RequestType.choices,
        default=RequestType.LESSON,
        db_index=True,
        help_text="The functional type of the item requiring approval",
    )
    category_name = models.CharField(
        max_length=120,
        blank=True,
        default="",
        db_index=True,
        help_text="Academic category name for quick filtering (e.g. 'HSC', 'SSC')",
    )
    course_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        db_index=True,
        help_text="Associated course title for quick filtering (e.g. 'HSC Chemistry — Paper 2')",
    )

    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="submitted_approval_requests",
        help_text="Teacher, creator, or staff member who submitted the item",
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_approval_reviews",
        help_text="Reviewer assigned to inspect and decide (Teacher, Admin, Super Admin)",
    )
    reviewer_role = models.CharField(
        max_length=40,
        blank=True,
        default="",
        help_text="Role badge of reviewer (e.g., 'Teacher', 'Admin', 'Super Admin')",
    )

    status = models.CharField(
        max_length=20,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.PENDING,
        db_index=True,
        help_text="Current approval state: pending, approved, or rejected",
    )

    # Optional generic relation to live academic model instance (Course, Lesson, MCQExam, TeacherProfile)
    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    object_id = models.PositiveIntegerField(null=True, blank=True)
    content_object = GenericForeignKey("content_type", "object_id")

    # Polymorphic content payload snapshot (Immutable snapshot at the time of submission)
    # Holds MCQ questions, Video URLs, Lesson HTML, CQ stimulus, Course outline, Profile diffs, etc.
    content_payload = models.JSONField(
        default=dict,
        blank=True,
        help_text="Detailed payload structure specific to the request_type (MCQ questions, video url, etc.)",
    )

    # Rejection feedback entered in 'Reject Approval' modal (#1066:17263)
    # Displayed in 'View Approval' modal (#1066:16772) under 'Review Feedback' banner
    rejection_reason = models.TextField(
        blank=True,
        default="",
        help_text="Explanation and constructive feedback provided when a request is rejected",
    )

    submitted_at = models.DateTimeField(auto_now_add=True, db_index=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="completed_approval_reviews",
        help_text="Admin or reviewer who finalized the decision",
    )

    class Meta:
        ordering = ["-submitted_at"]
        verbose_name = "Approval Request"
        verbose_name_plural = "Approval Requests"
        indexes = [
            models.Index(fields=["status", "-submitted_at"]),
            models.Index(fields=["request_type", "-submitted_at"]),
            models.Index(fields=["submitted_by", "-submitted_at"]),
            models.Index(fields=["reviewer", "-submitted_at"]),
            models.Index(fields=["course_name", "-submitted_at"]),
            models.Index(fields=["category_name", "-submitted_at"]),
        ]

    def save(self, *args, **kwargs):
        # Auto-populate reviewer_role from reviewer if blank
        if not self.reviewer_role and self.reviewer:
            role = getattr(self.reviewer, "role", "") or ""
            role_map = {
                "teacher": "Teacher",
                "manager": "Manager",
                "admin": "Admin",
                "super_admin": "Super Admin",
            }
            self.reviewer_role = role_map.get(role.lower(), role.capitalize() or "Admin")
        elif not self.reviewer_role and not self.reviewer:
            self.reviewer_role = "Admin"

        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.request_type.upper()}] {self.title} ({self.status}) - by {self.submitted_by}"
