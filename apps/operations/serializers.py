from apps.operations.models import ApprovalRequest
from decimal import Decimal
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
from apps.monitor.utils import log_admin_activity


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
    Matches Figma:
    - OPERATIONS -> Enrollments (#1027:8979)
    """
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    student_id = serializers.IntegerField(source="user.id", read_only=True)
    user_name = serializers.SerializerMethodField()
    student_name = serializers.SerializerMethodField()
    user_email = serializers.CharField(source="user.email", read_only=True)
    student_email = serializers.CharField(source="user.email", read_only=True)
    user_phone = serializers.CharField(source="user.phone_number", read_only=True)
    student_phone = serializers.CharField(source="user.phone_number", read_only=True)
    user_avatar = serializers.SerializerMethodField()
    student_avatar = serializers.SerializerMethodField()
    student_institution = serializers.SerializerMethodField()
    student_level = serializers.SerializerMethodField()
    course_id = serializers.IntegerField(source="course.id", read_only=True)
    course_title = serializers.CharField(source="course.name", read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    course_slug = serializers.CharField(source="course.slug", read_only=True)
    course_price = serializers.SerializerMethodField()
    category_id = serializers.SerializerMethodField()
    category_name = serializers.SerializerMethodField()
    subcategory_id = serializers.SerializerMethodField()
    subcategory_name = serializers.SerializerMethodField()
    granted_at_display = serializers.SerializerMethodField()
    granted_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CourseEnrollment
        fields = (
            "id",
            "user",
            "user_id",
            "student_id",
            "user_name",
            "student_name",
            "user_email",
            "student_email",
            "user_phone",
            "student_phone",
            "user_avatar",
            "student_avatar",
            "student_institution",
            "student_level",
            "course",
            "course_id",
            "course_title",
            "course_name",
            "course_slug",
            "course_price",
            "category_id",
            "category_name",
            "subcategory_id",
            "subcategory_name",
            "status",
            "granted_at",
            "granted_at_display",
            "granted_by",
            "granted_by_name",
            "updated_at",
        )
        read_only_fields = fields

    def get_user_name(self, obj):
        if obj.user:
            return obj.user.get_full_name() or obj.user.email
        return "Unknown"

    def get_student_name(self, obj):
        return self.get_user_name(obj)

    def get_user_avatar(self, obj):
        return get_user_avatar_url(obj.user, self.context.get("request"))

    def get_student_avatar(self, obj):
        return self.get_user_avatar(obj)

    def get_student_institution(self, obj):
        if obj.user:
            sp = getattr(obj.user, "student_profile", None)
            if sp:
                return getattr(sp, "student_institution", "") or ""
        return ""

    def get_student_level(self, obj):
        if obj.user:
            sp = getattr(obj.user, "student_profile", None)
            if sp:
                return getattr(sp, "student_level", "") or ""
        return ""

    def get_course_price(self, obj):
        if obj.course and obj.course.price is not None:
            return str(obj.course.price)
        return "0.00"

    def get_category_id(self, obj):
        if obj.course and obj.course.subcategory and obj.course.subcategory.category_id:
            return obj.course.subcategory.category_id
        return None

    def get_category_name(self, obj):
        if obj.course and obj.course.subcategory and obj.course.subcategory.category:
            return obj.course.subcategory.category.name
        return ""

    def get_subcategory_id(self, obj):
        if obj.course and obj.course.subcategory_id:
            return obj.course.subcategory_id
        return None

    def get_subcategory_name(self, obj):
        if obj.course and obj.course.subcategory:
            return obj.course.subcategory.name
        return ""

    def get_granted_at_display(self, obj):
        if obj.granted_at:
            return obj.granted_at.strftime("%d %b, %Y, %I:%M %p")
        return ""

    def get_granted_by_name(self, obj):
        if obj.granted_by:
            return obj.granted_by.get_full_name() or obj.granted_by.email
        return None


class AdminCreateManualEnrollmentSerializer(serializers.Serializer):
    """
    Serializer for manually enrolling a student in Operations -> Add Manual Enrollment.
    Matches Figma:
    - Add Manual Enrollment (#1027:5633)
    - course selected (#1027:6043)
    - selected Student (#1027:6942)
    """
    user_id = serializers.IntegerField(required=True)
    course_id = serializers.IntegerField(required=True)
    status = serializers.ChoiceField(
        choices=EnrollmentStatus.choices,
        default=EnrollmentStatus.ACTIVE,
        required=False,
    )
    enrollment_reason = serializers.CharField(
        required=False,
        allow_blank=True,
        default="Manual Enrollment by Admin",
    )
    payment_method = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )
    payment_amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        default=Decimal("0.00"),
    )
    payment_status = serializers.CharField(
        required=False,
        allow_blank=True,
        default="approved",
    )

    def create(self, validated_data):
        from django.shortcuts import get_object_or_404
        request = self.context.get("request")
        user = get_object_or_404(User, pk=validated_data["user_id"])
        course = get_object_or_404(Course, pk=validated_data["course_id"])
        granted_by = request.user if request and request.user.is_authenticated else None
        target_status = validated_data.get("status", EnrollmentStatus.ACTIVE)
        reason = validated_data.get("enrollment_reason", "Manual Enrollment by Admin")
        payment_amount = validated_data.get("payment_amount", Decimal("0.00"))
        payment_method = validated_data.get("payment_method", "").strip() or "other"
        payment_status = validated_data.get("payment_status", "approved").strip().lower()

        enrollment, _ = CourseEnrollment.objects.update_or_create(
            user=user,
            course=course,
            defaults={
                "status": target_status,
                "granted_by": granted_by,
                "granted_at": timezone.now(),
            },
        )

        # Optional payment tracking if payment info was provided
        if payment_amount and payment_amount > 0:
            sub_status = PaymentSubmissionStatus.APPROVED if payment_status in ("approved", "completed", "active") else PaymentSubmissionStatus.PENDING
            PaymentSubmission.objects.create(
                user=user,
                course=course,
                payment_method=payment_method,
                transaction_id=f"MANUAL-{enrollment.pk}-{int(timezone.now().timestamp())}",
                amount=payment_amount,
                note=f"Manual Enrollment: {reason}",
                status=sub_status,
                reviewed_by=granted_by if sub_status == PaymentSubmissionStatus.APPROVED else None,
                reviewed_at=timezone.now() if sub_status == PaymentSubmissionStatus.APPROVED else None,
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
                    "status": target_status,
                    "reason": reason,
                    "payment_amount": str(payment_amount),
                    "payment_method": payment_method,
                },
            )

        return enrollment


class AdminStudentSearchSerializer(serializers.ModelSerializer):
    """
    Serializer for 'Seaching Student' typeahead lookup in Add Manual Enrollment.
    Matches Figma:
    - Seaching Student (#1027:6493)
    - selected Student (#1027:6942)
    """
    user_id = serializers.IntegerField(source="id", read_only=True)
    full_name = serializers.SerializerMethodField()
    avatar = serializers.SerializerMethodField()
    institution_name = serializers.SerializerMethodField()
    class_level = serializers.SerializerMethodField()
    group = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "user_id",
            "full_name",
            "email",
            "phone_number",
            "avatar",
            "institution_name",
            "class_level",
            "group",
        )
        read_only_fields = fields

    def get_full_name(self, obj):
        return obj.get_full_name() or obj.email

    def get_avatar(self, obj):
        return get_user_avatar_url(obj, self.context.get("request"))

    def get_institution_name(self, obj):
        sp = getattr(obj, "student_profile", None)
        if sp:
            return getattr(sp, "student_institution", "") or ""
        return ""

    def get_class_level(self, obj):
        sp = getattr(obj, "student_profile", None)
        if sp:
            return getattr(sp, "student_level", "") or ""
        return ""

    def get_group(self, obj):
        sp = getattr(obj, "student_profile", None)
        if sp:
            return getattr(sp, "student_group", "") or ""
        return ""


class AdminCourseLookupSerializer(serializers.ModelSerializer):
    """
    Serializer for 'course selected' picker in Add Manual Enrollment.
    Matches Figma:
    - course selected (#1027:6043)
    """
    category_id = serializers.SerializerMethodField()
    category_name = serializers.SerializerMethodField()
    subcategory_id = serializers.SerializerMethodField()
    subcategory_name = serializers.SerializerMethodField()
    thumbnail = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()
    is_bundle = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = (
            "id",
            "name",
            "slug",
            "price",
            "category_id",
            "category_name",
            "subcategory_id",
            "subcategory_name",
            "thumbnail",
            "is_published",
            "is_bundle",
        )
        read_only_fields = fields

    def get_category_id(self, obj):
        if obj.subcategory and obj.subcategory.category_id:
            return obj.subcategory.category_id
        return None

    def get_category_name(self, obj):
        if obj.subcategory and obj.subcategory.category:
            return obj.subcategory.category.name
        return ""

    def get_subcategory_id(self, obj):
        if obj.subcategory_id:
            return obj.subcategory_id
        return None

    def get_subcategory_name(self, obj):
        if obj.subcategory:
            return obj.subcategory.name
        return ""

    def get_thumbnail(self, obj):
        img = getattr(obj, "cover_image", None) or getattr(obj, "thumbnail", None)
        if img:
            try:
                request = self.context.get("request")
                if request:
                    return request.build_absolute_uri(img.url)
                return img.url
            except Exception:
                return None
        return None

    def get_price(self, obj):
        if obj.price is not None:
            return str(obj.price)
        return "0.00"

    def get_is_bundle(self, obj):
        return False



# ==============================================================================
# APPROVALS SERIALIZERS (Figma: OPERATIONS -> Approvals #1066:14513 & #1066:15674)
# ==============================================================================

class ApprovalRequestListSerializer(serializers.ModelSerializer):
    request = serializers.SerializerMethodField()
    type = serializers.CharField(source="request_type")
    type_display = serializers.CharField(source="get_request_type_display", read_only=True)
    submitted_by = serializers.SerializerMethodField()
    reviewer = serializers.SerializerMethodField()
    submitted_at = serializers.SerializerMethodField()
    action = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalRequest
        fields = (
            "id",
            "request",
            "type",
            "type_display",
            "course_name",
            "category_name",
            "submitted_by",
            "reviewer",
            "submitted_at",
            "status",
            "action",
        )

    def get_request(self, obj):
        return {
            "title": obj.title,
            "subtitle": obj.subtitle,
        }

    def get_submitted_by(self, obj):
        request = self.context.get("request")
        user = obj.submitted_by
        return {
            "id": user.id if user else None,
            "name": (user.get_full_name() or user.email) if user else "Unknown",
            "email": user.email if user else "",
            "avatar": get_user_avatar_url(user, request),
        }

    def get_reviewer(self, obj):
        request = self.context.get("request")
        reviewer = obj.reviewer
        if not reviewer:
            return {
                "id": None,
                "name": "Admin",
                "email": "",
                "role": obj.reviewer_role or "Admin",
                "avatar": None,
            }
        return {
            "id": reviewer.id,
            "name": reviewer.get_full_name() or reviewer.email,
            "email": reviewer.email,
            "role": obj.reviewer_role or "Admin",
            "avatar": get_user_avatar_url(reviewer, request),
        }

    def get_submitted_at(self, obj):
        if not obj.submitted_at:
            return ""
        local_time = timezone.localtime(obj.submitted_at)
        # Matches Figma format: '11 Nov, 2026, 07:47 PM'
        return local_time.strftime("%d %b, %Y, %I:%M %p")

    def get_action(self, obj):
        # In Figma: Pending items show 'ReView', Approved/Rejected items show 'View'
        return "ReView" if obj.status == ApprovalRequest.ApprovalStatus.PENDING else "View"


class ApprovalRequestDetailSerializer(ApprovalRequestListSerializer):
    """
    Full detail serializer for Review Approval (#1066:16281) & View Approval (#1066:16772) modals.
    Delivers the polymorphic content_payload and review feedback / rejection reason.
    """
    reviewed_at = serializers.SerializerMethodField()
    reviewed_by = serializers.SerializerMethodField()

    class Meta(ApprovalRequestListSerializer.Meta):
        fields = ApprovalRequestListSerializer.Meta.fields + (
            "content_payload",
            "rejection_reason",
            "reviewed_at",
            "reviewed_by",
        )

    def get_reviewed_at(self, obj):
        if not obj.reviewed_at:
            return None
        local_time = timezone.localtime(obj.reviewed_at)
        return local_time.strftime("%d %b, %Y, %I:%M %p")

    def get_reviewed_by(self, obj):
        if not obj.reviewed_by:
            return None
        return {
            "id": obj.reviewed_by.id,
            "name": obj.reviewed_by.get_full_name() or obj.reviewed_by.email,
            "email": obj.reviewed_by.email,
        }


class ApprovalReviewActionSerializer(serializers.Serializer):
    """
    Action serializer for handling Approve & Reject decisions.
    """
    action = serializers.ChoiceField(choices=["approve", "reject"])
    rejection_reason = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Mandatory reason for rejection provided in Reject Approval modal",
    )

    def validate(self, attrs):
        action = attrs.get("action")
        reason = attrs.get("rejection_reason", "").strip()
        if action == "reject" and not reason:
            raise serializers.ValidationError({
                "rejection_reason": "A rejection reason must be provided when rejecting a request."
            })
        return attrs
