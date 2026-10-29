from django.utils import timezone
from rest_framework import serializers

from apps.authentication.models import User
from apps.courses.models import Course
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.payments.payments import (
    approve_payment_submission,
    reject_payment_submission,
)
from apps.access_management.utils import log_admin_activity


def get_user_avatar_url(user, request=None):
    if not user:
        return None
    profile = getattr(user, "student_profile", None) or getattr(user, "teacher_profile", None)
    if profile and getattr(profile, "profile_picture", None):
        try:
            url = profile.profile_picture.url
            if request:
                return request.build_absolute_uri(url)
            return url
        except Exception:
            return None
    return None


class AdminPaymentSubmissionSerializer(serializers.ModelSerializer):
    """
    Serializer for Payment Submissions List and Detail.
    Matches Figma:
    - OPERATIONS -> Payments (#1027:8322)
    - Review Payment Modal (#963:23967)
    - view Payment Modal (#1175:12568)
    """
    user_name = serializers.SerializerMethodField()
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_phone = serializers.CharField(source="user.phone_number", read_only=True)
    user_avatar = serializers.SerializerMethodField()

    course_name = serializers.CharField(source="course.name", read_only=True)
    course_title = serializers.CharField(source="course.name", read_only=True)
    course_fee = serializers.DecimalField(source="course.price", max_digits=10, decimal_places=2, read_only=True)
    category_name = serializers.SerializerMethodField()
    subcategory_name = serializers.SerializerMethodField()

    payment_from = serializers.CharField(source="bkash_phone_number", read_only=True)
    reviewed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PaymentSubmission
        fields = (
            "id",
            "user",
            "user_name",
            "user_email",
            "user_phone",
            "user_avatar",
            "course",
            "course_name",
            "course_title",
            "course_fee",
            "category_name",
            "subcategory_name",
            "payment_method",
            "transaction_id",
            "payment_from",
            "bkash_phone_number",
            "amount",
            "note",
            "status",
            "rejection_reason",
            "reviewed_by",
            "reviewed_by_name",
            "reviewed_at",
            "submitted_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.get_full_name()
        return "Unknown Student"

    def get_user_avatar(self, obj):
        return get_user_avatar_url(obj.user, self.context.get("request"))

    def get_category_name(self, obj):
        if obj.course and obj.course.subcategory and obj.course.subcategory.category:
            return obj.course.subcategory.category.name
        return ""

    def get_subcategory_name(self, obj):
        if obj.course and obj.course.subcategory:
            return obj.course.subcategory.name
        return ""

    def get_reviewed_by_name(self, obj):
        if obj.reviewed_by:
            return obj.reviewed_by.get_full_name()
        return None


class AdminPaymentReviewActionSerializer(serializers.Serializer):
    """
    Serializer for Review Payment action:
    - Approve Payment (Modal #963:23967)
    - Reject Payment (Modal #963:24349)
    """
    action = serializers.ChoiceField(choices=["approve", "reject"])
    rejection_reason = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        submission = self.context.get("submission")
        if submission and submission.status != PaymentSubmissionStatus.PENDING:
            raise serializers.ValidationError(
                f"This payment submission has already been reviewed (status: {submission.status}). It cannot be modified again."
            )

        action = attrs.get("action")
        rejection_reason = (attrs.get("rejection_reason") or "").strip()
        if action == "reject" and not rejection_reason:
            raise serializers.ValidationError({
                "rejection_reason": "Rejection reason is required when rejecting a payment submission."
            })
        return attrs

    def save(self):
        submission = self.context.get("submission")
        request = self.context.get("request")
        action = self.validated_data["action"]
        rejection_reason = self.validated_data.get("rejection_reason", "").strip()
        reviewer = request.user if request and request.user.is_authenticated else None

        if action == "approve":
            enrollment = approve_payment_submission(submission, reviewed_by=reviewer)
            if request:
                log_admin_activity(
                    request=request,
                    action="payment.approved",
                    resource="Payments",
                    description=f"Approved payment #{submission.pk} (TrxID: {submission.transaction_id}) for {submission.user}.",
                    details={
                        "submission_id": submission.pk,
                        "transaction_id": submission.transaction_id,
                        "amount": str(submission.amount),
                        "enrollment_id": enrollment.pk if enrollment else None,
                    },
                )
            msg = "Payment submission approved and student enrolled successfully."
        else:
            submission = reject_payment_submission(
                submission,
                reviewed_by=reviewer,
                rejection_reason=rejection_reason,
            )
            if request:
                log_admin_activity(
                    request=request,
                    action="payment.rejected",
                    resource="Payments",
                    description=f"Rejected payment #{submission.pk} (TrxID: {submission.transaction_id}). Reason: {rejection_reason}",
                    details={
                        "submission_id": submission.pk,
                        "transaction_id": submission.transaction_id,
                        "rejection_reason": rejection_reason,
                    },
                )
            msg = "Payment submission rejected."

        return submission, msg


class AdminManualEnrollmentSerializer(serializers.ModelSerializer):
    """
    Serializer for listing course enrollments in Operations -> Enrollments.
    """
    user_name = serializers.SerializerMethodField()
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_avatar = serializers.SerializerMethodField()
    course_title = serializers.CharField(source="course.name", read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    granted_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CourseEnrollment
        fields = (
            "id",
            "user",
            "user_name",
            "user_email",
            "user_avatar",
            "course",
            "course_title",
            "course_name",
            "status",
            "granted_at",
            "granted_by",
            "granted_by_name",
            "updated_at",
        )
        read_only_fields = fields

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.get_full_name()
        return "Unknown"

    def get_user_avatar(self, obj):
        return get_user_avatar_url(obj.user, self.context.get("request"))

    def get_granted_by_name(self, obj):
        if obj.granted_by:
            return obj.granted_by.get_full_name()
        return None


class AdminCreateManualEnrollmentSerializer(serializers.Serializer):
    """
    Serializer for manually enrolling a student in Operations -> Enrollments.
    """
    user_id = serializers.IntegerField(required=True)
    course_id = serializers.IntegerField(required=True)
    enrollment_reason = serializers.CharField(required=False, allow_blank=True, default="Manual Enrollment by Admin")

    def create(self, validated_data):
        from django.shortcuts import get_object_or_404
        request = self.context.get("request")
        user = get_object_or_404(User, pk=validated_data["user_id"])
        course = get_object_or_404(Course, pk=validated_data["course_id"])
        granted_by = request.user if request and request.user.is_authenticated else None

        enrollment, _ = CourseEnrollment.objects.update_or_create(
            user=user,
            course=course,
            defaults={
                "status": EnrollmentStatus.ACTIVE,
                "granted_by": granted_by,
                "granted_at": timezone.now(),
            },
        )

        if request:
            log_admin_activity(
                request=request,
                action="enrollment.manual_created",
                resource="Enrollments",
                description=f"Manually enrolled student '{user.get_full_name() or user.email}' in course '{course.name}'.",
                details={
                    "student_id": user.pk,
                    "course_id": course.pk,
                    "reason": validated_data.get("enrollment_reason", ""),
                },
            )

        return enrollment

