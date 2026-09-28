from decimal import Decimal

from django.conf import settings
from django.db import models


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


class PaymentInstruction(models.Model):
    payment_method_name = models.CharField(max_length=20, choices=PaymentMethod.choices, default=PaymentMethod.OTHER)
    instruction = models.TextField(blank=True, default="")
    image = models.ImageField(upload_to="payment_instructions/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "content_paymentinstruction"
        ordering = ["payment_method_name", "-created_at"]


class PaymentSubmission(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payment_submissions")
    course = models.ForeignKey("courses.Course", on_delete=models.CASCADE, related_name="payment_submissions")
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
        indexes = [
            models.Index(fields=["course", "status", "submitted_at"]),
            models.Index(fields=["user", "status", "submitted_at"]),
            models.Index(fields=["transaction_id"]),
        ]


class Coupon(models.Model):
    code = models.CharField(max_length=50, unique=True)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    is_active = models.BooleanField(default=True)
    starts_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Order(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="orders")
    coupon = models.ForeignKey(Coupon, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders")
    status = models.CharField(max_length=20, default="pending")
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    total = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    currency = models.CharField(max_length=3, default="BDT")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    course = models.ForeignKey("courses.Course", on_delete=models.PROTECT, null=True, blank=True, related_name="order_items")
    bundle = models.ForeignKey("courses.Bundle", on_delete=models.PROTECT, null=True, blank=True, related_name="order_items")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    quantity = models.PositiveIntegerField(default=1)


class Transaction(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="transactions")
    gateway = models.CharField(max_length=30, default="manual")
    transaction_id = models.CharField(max_length=255, unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    status = models.CharField(max_length=20, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
