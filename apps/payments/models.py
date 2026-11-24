from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q


class EnrollmentStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    PENDING = "pending", "Pending"
    REVOKED = "revoked", "Revoked"


class PaymentSubmissionStatus(models.TextChoices):
    PENDING = "pending", "Pending review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class PaymentMethod(models.TextChoices):
    BKASH = "bkash", "bKash"
    NAGAD = "nagad", "Nagad"
    BANK = "bank", "Bank Transfer"
    OTHER = "other", "Other"


class CourseEnrollment(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_enrollments")
    course = models.ForeignKey("courses.Course", on_delete=models.CASCADE, related_name="enrollments")
    status = models.CharField(max_length=20, choices=EnrollmentStatus.choices, default=EnrollmentStatus.ACTIVE)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="granted_course_enrollments")
    granted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "content_courseenrollment"
        ordering = ["-granted_at"]
        constraints = [models.UniqueConstraint(fields=["user", "course"], name="uniq_enrollment_per_user_course")]
        indexes = [models.Index(fields=["user", "status"]), models.Index(fields=["course", "status"])]

    def _update_course_enrollment_count(self, course_id=None):
        target_course_id = course_id or self.course_id
        if target_course_id:
            from apps.courses.models import Course
            active_count = CourseEnrollment.objects.filter(
                course_id=target_course_id, status=EnrollmentStatus.ACTIVE
            ).count()
            Course.objects.filter(pk=target_course_id).update(enrollment_count=active_count)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self._update_course_enrollment_count()

    def delete(self, *args, **kwargs):
        course_id = self.course_id
        super().delete(*args, **kwargs)
        self._update_course_enrollment_count(course_id=course_id)



class PaymentSubmission(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payment_submissions")
    course = models.ForeignKey("courses.Course", on_delete=models.CASCADE, related_name="payment_submissions", blank=True, null=True)
    bundle = models.ForeignKey("courses.Bundle", on_delete=models.CASCADE, related_name="payment_submissions", blank=True, null=True)
    payment_method = models.CharField(max_length=20, default="other")
    transaction_id = models.CharField(max_length=255)
    bkash_phone_number = models.CharField(max_length=20, blank=True, default="")
    note = models.TextField(blank=True, default="")
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    status = models.CharField(max_length=20, choices=PaymentSubmissionStatus.choices, default=PaymentSubmissionStatus.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, blank=True, null=True, related_name="reviewed_payment_submissions")
    reviewed_at = models.DateTimeField(blank=True, null=True)
    rejection_reason = models.TextField(blank=True, default="")
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "content_paymentsubmission"
        ordering = ["-submitted_at"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(course__isnull=False, bundle__isnull=True) | Q(course__isnull=True, bundle__isnull=False)),
                name="payment_submission_one_target",
            ),
        ]
        indexes = [
            models.Index(fields=["course", "status", "submitted_at"]),
            models.Index(fields=["user", "status", "submitted_at"]),
            models.Index(fields=["transaction_id"]),
        ]
