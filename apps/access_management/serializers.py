from rest_framework import serializers
from apps.authentication.models import User, OTP, UserRole
from apps.student_dashboard.models import StudentDeviceSession, StudentProfile
from apps.teacher_dashboard.models import TeacherProfile, TeacherAccess
from apps.payments.models import CourseEnrollment, PaymentSubmission, EnrollmentStatus, PaymentSubmissionStatus
from apps.access_management.models import AdminActivityLog, SystemPermission, UserSystemPermission
from apps.access_management.default_permissions import FIGMA_RESOURCE_MATRIX


# ==============================================================================
# Activity Log Serializer
# ==============================================================================

class AdminActivityLogSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()
    actor_email = serializers.SerializerMethodField()

    class Meta:
        model = AdminActivityLog
        fields = (
            "id",
            "actor",
            "actor_name",
            "actor_email",
            "action",
            "resource",
            "description",
            "details",
            "ip_address",
            "created_at",
        )

    def get_actor_name(self, obj):
        if not obj.actor:
            return "System"
        return obj.actor.get_full_name() or obj.actor.email or f"User #{obj.actor.id}"

    def get_actor_email(self, obj):
        return obj.actor.email if obj.actor else ""


# ==============================================================================
# Permission Matrix Serializers (Figma: Access Management -> Roles & Permissions)
# ==============================================================================

class SystemPermissionSerializer(serializers.ModelSerializer):
    module_display = serializers.CharField(source="get_module_display", read_only=True)

    class Meta:
        model = SystemPermission
        fields = (
            "id",
            "name",
            "codename",
            "module",
            "module_display",
            "resource_slug",
            "resource_name",
            "action_type",
            "description",
            "is_active",
            "created_at",
        )


class UserSummarySerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()
    avatar = serializers.SerializerMethodField()
    institution = serializers.SerializerMethodField()
    level = serializers.SerializerMethodField()
    group = serializers.SerializerMethodField()
    education = serializers.SerializerMethodField()
    experience_years = serializers.SerializerMethodField()
    teaching_subject = serializers.SerializerMethodField()
    bio = serializers.SerializerMethodField()
    quote = serializers.SerializerMethodField()
    assigned_teacher = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "phone_number",
            "full_name",
            "role",
            "avatar",
            "is_active",
            "is_staff",
            "is_superuser",
            "is_verified",
            "institution",
            "level",
            "group",
            "education",
            "experience_years",
            "teaching_subject",
            "bio",
            "quote",
            "assigned_teacher",
            "date_joined",
        )

    def get_full_name(self, obj):
        sp = getattr(obj, "student_profile", None)
        if sp and sp.full_name:
            return sp.full_name
        tp = getattr(obj, "teacher_profile", None)
        if tp and tp.full_name:
            return tp.full_name
        name = getattr(obj, "full_name", "")
        return name() if callable(name) else (name or "")

    def get_avatar(self, obj):
        req = self.context.get("request")
        sp = getattr(obj, "student_profile", None)
        if sp and sp.profile_picture:
            return req.build_absolute_uri(sp.profile_picture.url) if req else sp.profile_picture.url
        tp = getattr(obj, "teacher_profile", None)
        if tp and tp.profile_picture:
            return req.build_absolute_uri(tp.profile_picture.url) if req else tp.profile_picture.url
        return None

    def get_institution(self, obj):
        sp = getattr(obj, "student_profile", None)
        if sp and sp.student_institution:
            return sp.student_institution
        tp = getattr(obj, "teacher_profile", None)
        if tp and tp.teacher_institution:
            return tp.teacher_institution
        return ""

    def get_level(self, obj):
        sp = getattr(obj, "student_profile", None)
        if sp and sp.student_level:
            return sp.student_level
        return ""

    def get_group(self, obj):
        sp = getattr(obj, "student_profile", None)
        if sp and getattr(sp, "student_group", None):
            return sp.student_group
        return ""

    def get_education(self, obj):
        tp = getattr(obj, "teacher_profile", None)
        return tp.teacher_qualification if tp else ""

    def get_experience_years(self, obj):
        tp = getattr(obj, "teacher_profile", None)
        return tp.teacher_experience_years if tp else None

    def get_teaching_subject(self, obj):
        tp = getattr(obj, "teacher_profile", None)
        if tp and tp.teacher_subject:
            if isinstance(tp.teacher_subject, list):
                return tp.teacher_subject
            return [s.strip() for s in str(tp.teacher_subject).split(",") if s.strip()]
        return []

    def get_bio(self, obj):
        tp = getattr(obj, "teacher_profile", None)
        return tp.bio if tp else ""

    def get_quote(self, obj):
        tp = getattr(obj, "teacher_profile", None)
        return tp.quote if tp else ""

    def get_assigned_teacher(self, obj):
        if obj.role == UserRole.MANAGER:
            try:
                grant = obj.teacher_accesses.select_related("teacher__user").first()
                if grant and grant.teacher:
                    t = grant.teacher
                    req = self.context.get("request")
                    avatar_url = (
                        req.build_absolute_uri(t.profile_picture.url)
                        if req and t.profile_picture
                        else (t.profile_picture.url if t.profile_picture else None)
                    )
                    return {
                        "id": t.id,
                        "user_id": t.user_id,
                        "name": t.full_name or (t.user.get_full_name() if t.user else "") or t.user.email,
                        "email": t.user.email if t.user else "",
                        "phone_number": t.user.phone_number if t.user else "",
                        "avatar": avatar_url,
                        "institution": t.teacher_institution or "",
                    }
            except Exception:
                pass
        return None


class PermissionMatrixRowSerializer(serializers.Serializer):
    resource = serializers.CharField()
    resource_slug = serializers.CharField()
    view = serializers.BooleanField(default=False)
    edit = serializers.BooleanField(default=False)
    delete = serializers.BooleanField(default=False)
    publish = serializers.BooleanField(default=False, required=False)
    available_actions = serializers.ListField(child=serializers.CharField(), default=list)


class UserPermissionMatrixResponseSerializer(serializers.Serializer):
    user = UserSummarySerializer()
    role = serializers.CharField()
    is_super_admin = serializers.BooleanField()
    total_assigned = serializers.IntegerField()
    matrix = PermissionMatrixRowSerializer(many=True)


class UserPermissionMatrixSaveSerializer(serializers.Serializer):
    """
    Accepts either a flat list of permission_codenames, or a structured matrix list.
    """
    permission_codenames = serializers.ListField(
        child=serializers.CharField(max_length=100, trim_whitespace=True),
        required=False,
        allow_empty=True,
    )
    matrix = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        allow_empty=True,
    )


# ==============================================================================
# User Management Serializers (Figma: Add Users Modal & Management Table)
# ==============================================================================

class AdminUserManagementSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(required=False, allow_blank=True)
    # Common avatar upload
    profile_picture = serializers.ImageField(write_only=True, required=False, allow_null=True)

    # Student tab fields
    institution_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    class_level = serializers.CharField(write_only=True, required=False, allow_blank=True)
    group = serializers.CharField(write_only=True, required=False, allow_blank=True)

    # Teacher tab fields
    education = serializers.CharField(write_only=True, required=False, allow_blank=True)
    experience_years = serializers.IntegerField(write_only=True, required=False, allow_null=True)
    teaching_subject = serializers.CharField(write_only=True, required=False, allow_blank=True)
    bio = serializers.CharField(write_only=True, required=False, allow_blank=True)
    quote = serializers.CharField(write_only=True, required=False, allow_blank=True)

    # Manager tab fields
    assigned_teacher_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)

    # Verification toggles matching Figma
    email_verified = serializers.BooleanField(write_only=True, required=False, allow_null=True, default=None)
    phone_verified = serializers.BooleanField(write_only=True, required=False, allow_null=True, default=None)
    account_verified = serializers.BooleanField(write_only=True, required=False, allow_null=True, default=None)

    # Password & admin access
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    confirm_password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    admin_access = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model = User
        fields = (
            "id",
            "full_name",
            "email",
            "phone_number",
            "role",
            "is_active",
            "is_staff",
            "is_superuser",
            "is_verified",
            "date_joined",
            "password",
            "confirm_password",
            "profile_picture",
            "institution_name",
            "class_level",
            "group",
            "education",
            "experience_years",
            "teaching_subject",
            "bio",
            "quote",
            "assigned_teacher_id",
            "email_verified",
            "phone_verified",
            "account_verified",
            "admin_access",
        )
        read_only_fields = ("date_joined", "is_superuser")

    def validate(self, attrs):
        password = attrs.get("password")
        confirm_password = attrs.get("confirm_password")
        if password and confirm_password is not None:
            if password != confirm_password:
                raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return attrs


# ==============================================================================
# Operations Serializers: Device Sessions & OTPs
# ==============================================================================

class AdminDeviceSessionSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_name = serializers.CharField(source="user.get_full_name", read_only=True)

    class Meta:
        model = StudentDeviceSession
        fields = (
            "id",
            "user",
            "user_email",
            "user_name",
            "device_identifier",
            "device_name",
            "ip_address",
            "user_agent",
            "last_active",
            "created_at",
        )


class AdminOTPLogSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_name = serializers.CharField(source="user.get_full_name", read_only=True)

    class Meta:
        model = OTP
        fields = (
            "id",
            "user",
            "user_email",
            "user_name",
            "code",
            "channel",
            "pending_contact",
            "is_used",
            "created_at",
            "expires_at",
        )


# ==============================================================================
# Operations Serializers: Payments & Manual Enrollments
# ==============================================================================

class AdminPaymentSubmissionSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_name = serializers.CharField(source="user.get_full_name", read_only=True)
    user_phone = serializers.CharField(source="user.phone_number", read_only=True)
    course_title = serializers.CharField(source="course.title", read_only=True)
    course_price = serializers.DecimalField(source="course.price", max_digits=10, decimal_places=2, read_only=True)
    reviewed_by_name = serializers.CharField(source="reviewed_by.get_full_name", read_only=True)

    class Meta:
        model = PaymentSubmission
        fields = (
            "id",
            "user",
            "user_name",
            "user_email",
            "user_phone",
            "course",
            "course_title",
            "course_price",
            "payment_instruction",
            "payment_method",
            "account_number",
            "transaction_id",
            "amount_paid",
            "deposit_slip_image",
            "student_note",
            "status",
            "rejection_reason",
            "submitted_at",
            "reviewed_by",
            "reviewed_by_name",
            "reviewed_at",
        )


class AdminPaymentReviewActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["approve", "reject"])
    rejection_reason = serializers.CharField(required=False, allow_blank=True, default="")


class AdminManualEnrollmentSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_name = serializers.CharField(source="user.get_full_name", read_only=True)
    course_title = serializers.CharField(source="course.title", read_only=True)

    class Meta:
        model = CourseEnrollment
        fields = (
            "id",
            "user",
            "user_name",
            "user_email",
            "course",
            "course_title",
            "status",
            "granted_at",
            "granted_by",
            "expires_at",
        )


class AdminCreateManualEnrollmentSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(required=True)
    course_id = serializers.IntegerField(required=False)
    enrollment_reason = serializers.CharField(required=False, allow_blank=True, default="Manual Enrollment by Admin")
    payment_method = serializers.CharField(required=False, default="manual")
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, default=0)
