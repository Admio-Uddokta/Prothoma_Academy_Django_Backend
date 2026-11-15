from django.utils import timezone
from rest_framework import serializers
from apps.authentication.models import OTP, User
from apps.student_dashboard.models import StudentDeviceSession
from apps.operations.models import ApprovalRequest
from apps.payments.serializers.teacher import (
    AdminCourseLookupSerializer,
    AdminCreateManualEnrollmentSerializer,
    AdminManualEnrollmentSerializer,
    AdminPaymentReviewActionSerializer,
    AdminPaymentSubmissionSerializer,
    AdminStudentSearchSerializer,
    get_user_avatar_url,
)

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
        avatar = get_user_avatar_url(user, request)
        return {
            "id": user.id if user else None,
            "name": (user.get_full_name() or user.email) if user else "Unknown",
            "email": user.email if user else "",
            "avatar": avatar,
            "profile_image": avatar,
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
                "profile_image": None,
            }
        avatar = get_user_avatar_url(reviewer, request)
        return {
            "id": reviewer.id,
            "name": reviewer.get_full_name() or reviewer.email,
            "email": reviewer.email,
            "role": obj.reviewer_role or "Admin",
            "avatar": avatar,
            "profile_image": avatar,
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

    def get_content_payload(self, obj):
        payload = obj.content_payload or {}
        if payload.get("workflow_action"):
            return payload.get("display_changes") or payload.get("payload", {})
        return payload


class ApprovalRequestDetailSerializer(ApprovalRequestListSerializer):
    """
    Full detail serializer for Review Approval (#1066:16281) & View Approval (#1066:16772) modals.
    Delivers the polymorphic content_payload and review feedback / rejection reason.
    """
    reviewed_at = serializers.SerializerMethodField()
    reviewed_by = serializers.SerializerMethodField()
    content_payload = serializers.SerializerMethodField()
    current_data = serializers.SerializerMethodField()
    new_data = serializers.SerializerMethodField()

    class Meta(ApprovalRequestListSerializer.Meta):
        fields = ApprovalRequestListSerializer.Meta.fields + (
            "content_payload",
            "current_data",
            "new_data",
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

    def _snapshots(self, obj):
        cache = getattr(obj, "_snapshots_cache", None)
        if cache is None:
            from apps.access_management.approval_views import get_approval_snapshots
            cache = get_approval_snapshots(obj, self.context.get("request"))
            obj._snapshots_cache = cache
        return cache

    def get_current_data(self, obj):
        current, _ = self._snapshots(obj)
        return current

    def get_new_data(self, obj):
        _, new = self._snapshots(obj)
        return new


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


# ==============================================================================
# Operations Serializers: Device Sessions & OTPs
# ==============================================================================

class AdminDeviceSessionListSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_name = serializers.CharField(source="user.get_full_name", read_only=True)
    user_phone = serializers.CharField(source="user.phone_number", read_only=True)
    user_avatar = serializers.SerializerMethodField()

    class Meta:
        model = StudentDeviceSession
        fields = (
            "id",
            "user",
            "user_email",
            "user_name",
            "user_phone",
            "user_avatar",
            "device_name",
            "device_type",
            "ip_address",
            "is_active",
            "created_at",
            "last_seen",
        )

    def get_user_avatar(self, obj):
        profile = getattr(obj.user, "student_profile", None)
        if profile and profile.profile_picture:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(profile.profile_picture.url)
            return profile.profile_picture.url
        return None


class AdminDeviceSessionDetailSerializer(serializers.ModelSerializer):
    user_details = serializers.SerializerMethodField()

    class Meta:
        model = StudentDeviceSession
        fields = (
            "id",
            "user",
            "user_details",
            "device_name",
            "device_type",
            "user_agent",
            "ip_address",
            "jti",
            "is_active",
            "created_at",
            "last_seen",
            "expires_at",
            "revoked_at",
            "revoked_reason",
        )

    def get_user_details(self, obj):
        user = obj.user
        profile = getattr(user, "student_profile", None)
        avatar = None
        if profile and profile.profile_picture:
            request = self.context.get("request")
            if request:
                avatar = request.build_absolute_uri(profile.profile_picture.url)
            else:
                avatar = profile.profile_picture.url

        return {
            "id": user.id,
            "name": user.get_full_name(),
            "email": user.email,
            "phone_number": getattr(user, "phone_number", ""),
            "avatar": avatar,
            "institution": getattr(profile, "institution", "") if profile else "",
            "class_level": getattr(profile, "class_level", "") if profile else "",
            "academic_group": getattr(profile, "academic_group", "") if profile else "",
        }




class AdminOTPLogSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_name = serializers.CharField(source="user.get_full_name", read_only=True)
    user_avatar = serializers.SerializerMethodField()
    user_role = serializers.CharField(source="user.role", read_only=True)    

    class Meta:
        model = OTP
        fields = (
            "id",
            "user",
            "user_email",
            "user_name",
            "user_avatar",
            "user_role",
            "code",
            "channel",
            "is_used",
            "created_at",
            "expires_at",
        )

    def get_user_avatar(self, obj):
        if not obj.user:
            return None
        profile = getattr(obj.user, "student_profile", None) or getattr(obj.user, "teacher_profile", None)
        if profile and getattr(profile, "profile_picture", None):
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(profile.profile_picture.url)
            return profile.profile_picture.url
        return None
