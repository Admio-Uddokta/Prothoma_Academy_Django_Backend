from rest_framework import serializers
from apps.authentication.models import User, OTP, UserRole
from apps.student_dashboard.models import StudentDeviceSession, StudentProfile
from apps.teacher_dashboard.models import TeacherProfile, TeacherAccess
from apps.payments.models import CourseEnrollment, PaymentSubmission, EnrollmentStatus, PaymentSubmissionStatus
from apps.access_management.models import SystemPermission, UserSystemPermission, ManagerProfile
from apps.access_management.default_permissions import (
    FIGMA_RESOURCE_MATRIX,
    TEACHER_MANAGER_RESOURCES,
    get_teacher_manager_permission_matrix,
)
from django.db import transaction
from apps.access_management.services import apply_manager_permissions, create_managed_user
from apps.monitor.utils import log_admin_activity
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.courses.models import Course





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
    profile_picture = serializers.SerializerMethodField()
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
            "profile_picture",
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
        mp = getattr(obj, "manager_profile", None)
        if mp and mp.full_name:
            return mp.full_name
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
        mp = getattr(obj, "manager_profile", None)
        if mp and mp.profile_picture:
            return req.build_absolute_uri(mp.profile_picture.url) if req else mp.profile_picture.url
        return None

    def get_profile_picture(self, obj):
        return self.get_avatar(obj)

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
    add = serializers.BooleanField(default=False, required=False)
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
    Accepts:
    - permissions / permission_codenames / codenames: list of strings (e.g. ['course.view', 'course.edit'])
    - matrix: list of row dicts (e.g. [{'resource_slug': 'course', 'view': True, ...}])
    - raw lists directly: ['course.view', ...] or [{'resource_slug': 'course', ...}]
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

    def to_internal_value(self, data):
        import json
        if isinstance(data, list):
            if data and isinstance(data[0], str):
                data = {"permission_codenames": data}
            elif data and isinstance(data[0], dict):
                data = {"matrix": data}
            else:
                data = {"permission_codenames": []}
        elif hasattr(data, "dict"):
            data = data.dict()
        elif hasattr(data, "copy"):
            data = data.copy()
        elif isinstance(data, dict):
            data = dict(data)

        if isinstance(data, dict):
            if "data" in data and isinstance(data["data"], (dict, list)):
                inner = data["data"]
                if isinstance(inner, list):
                    return self.to_internal_value(inner)
                data = inner

            if "permissions" in data and "permission_codenames" not in data:
                data["permission_codenames"] = data.get("permissions")
            elif "codenames" in data and "permission_codenames" not in data:
                data["permission_codenames"] = data.get("codenames")

            if isinstance(data.get("matrix"), str):
                try:
                    data["matrix"] = json.loads(data["matrix"])
                except Exception:
                    pass
            if isinstance(data.get("permission_codenames"), str):
                try:
                    data["permission_codenames"] = json.loads(data["permission_codenames"])
                except Exception:
                    pass

        return super().to_internal_value(data)

    def get_target_codenames(self):
        target_codenames = set()
        if "permission_codenames" in self.validated_data and self.validated_data["permission_codenames"] is not None:
            target_codenames.update(c.strip().lower() for c in self.validated_data["permission_codenames"] if c)

        if "matrix" in self.validated_data and self.validated_data["matrix"]:
            for row in self.validated_data["matrix"]:
                r_slug = row.get("resource_slug", "").strip().lower()
                if not r_slug:
                    continue
                if row.get("view") or row.get("can_view"):
                    target_codenames.add(f"{r_slug}.view")
                if row.get("edit") or row.get("add") or row.get("can_edit") or row.get("can_add"):
                    target_codenames.add(f"{r_slug}.edit")
                if row.get("delete") or row.get("can_delete"):
                    target_codenames.add(f"{r_slug}.delete")
                if row.get("publish") or row.get("can_publish"):
                    target_codenames.add(f"{r_slug}.publish")

                if "actions" in row and isinstance(row["actions"], list):
                    for a in row["actions"]:
                        if isinstance(a, str) and a.strip():
                            action_name = a.strip().lower()
                            if action_name == "add":
                                action_name = "edit"
                            target_codenames.add(f"{r_slug}.{action_name}")

        return target_codenames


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

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "avatar" in mutable_data and "profile_picture" not in mutable_data:
            mutable_data["profile_picture"] = mutable_data["avatar"]
        if "profile_picture" in mutable_data:
            val = mutable_data["profile_picture"]
            if isinstance(val, str) or val is None:
                mutable_data.pop("profile_picture")
        return super().to_internal_value(mutable_data)

    def validate(self, attrs):
        email = attrs.get("email")
        phone = attrs.get("phone_number")
        password = attrs.get("password")
        confirm_password = attrs.get("confirm_password")

        if not self.instance:
            if not email and not phone:
                raise serializers.ValidationError("Either email or phone number is required.")
            if not password:
                raise serializers.ValidationError({"password": "Password is required."})
            if email and User.objects.filter(email=email.lower()).exists():
                raise serializers.ValidationError({"email": "Email is already registered."})
            if phone and User.objects.filter(phone_number=phone).exists():
                raise serializers.ValidationError({"phone_number": "Phone number is already registered."})

        if password and confirm_password is not None:
            if password != confirm_password:
                raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return attrs

    def create(self, validated_data):
        
        request = self.context.get("request")
        files = request.FILES if request else None
        return create_managed_user(validated_data=validated_data, files=files, request=request)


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


# Alias for backward compatibility
AdminDeviceSessionSerializer = AdminDeviceSessionListSerializer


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



class TeacherManagerMatrixRowSerializer(serializers.Serializer):
    resource = serializers.CharField()
    resource_slug = serializers.CharField()
    view = serializers.BooleanField(default=True)
    edit = serializers.BooleanField(default=True)
    delete = serializers.BooleanField(default=False)
    publish = serializers.BooleanField(default=True)
    add = serializers.BooleanField(required=False, default=True)  # Backward-compatible alias for edit


class TeacherManagerCardSerializer(serializers.ModelSerializer):
    """
    Serializer for the Manager Card Grid (Figma #960:15709).
    Includes Active/Inactive badge status, portrait photo, name, email, phone, and metadata.
    """
    full_name = serializers.SerializerMethodField()
    avatar = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    assigned_at = serializers.SerializerMethodField()
    total_permissions = serializers.SerializerMethodField()
    teacher = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "full_name",
            "email",
            "phone_number",
            "avatar",
            "is_active",
            "status",
            "date_joined",
            "assigned_at",
            "total_permissions",
            "teacher",
        )

    def get_full_name(self, obj):
        mp = getattr(obj, "manager_profile", None)
        if mp and mp.full_name:
            return mp.full_name
        name = getattr(obj, "full_name", "")
        return name() if callable(name) else (name or obj.email or f"Manager #{obj.id}")

    def get_avatar(self, obj):
        req = self.context.get("request")
        mp = getattr(obj, "manager_profile", None)
        if mp and mp.profile_picture:
            return req.build_absolute_uri(mp.profile_picture.url) if req else mp.profile_picture.url
        return None

    def get_status(self, obj):
        return "Active" if obj.is_active else "Inactive"

    def get_assigned_at(self, obj):
        grant = getattr(obj, "_teacher_access_cache", None)
        if grant is None:
            grant = obj.teacher_accesses.select_related("teacher__user").first()
        return grant.created_at if grant else None

    def get_total_permissions(self, obj):
        return obj.user_system_permissions.filter(permission__is_active=True).count()

    def get_teacher(self, obj):
        grant = getattr(obj, "_teacher_access_cache", None)
        if grant is None:
            grant = obj.teacher_accesses.select_related("teacher__user").first()
        if grant and grant.teacher:
            t = grant.teacher
            return {
                "id": t.id,
                "user_id": t.user_id,
                "name": t.full_name or (t.user.get_full_name() if t.user else "") or t.user.email,
                "email": t.user.email if t.user else "",
            }
        return None


class TeacherManagerCreateSerializer(serializers.Serializer):
    """
    Serializer for creating a Manager under a Teacher (Figma #960:19720).
    Captures Basic Information + Permission Matrix across the 9 resources.
    """
    full_name = serializers.CharField(max_length=160, required=True, trim_whitespace=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=True, min_length=6)
    confirm_password = serializers.CharField(write_only=True, required=True)
    profile_picture = serializers.ImageField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False, default=True)
    account_status = serializers.BooleanField(required=False, default=None)

    teacher_id = serializers.IntegerField(required=False, allow_null=True)

    matrix = serializers.ListField(child=serializers.DictField(), required=False, allow_empty=True)
    permissions = serializers.ListField(child=serializers.CharField(max_length=100), required=False, allow_empty=True)

    def to_internal_value(self, data):
        import json
        if hasattr(data, "dict"):
            data = data.dict()
        elif hasattr(data, "copy"):
            data = data.copy()
        if isinstance(data.get("matrix"), str):
            try:
                data["matrix"] = json.loads(data["matrix"])
            except Exception:
                pass
        if isinstance(data.get("permissions"), str):
            try:
                data["permissions"] = json.loads(data["permissions"])
            except Exception:
                pass
        return super().to_internal_value(data)

    def validate(self, attrs):
        email = attrs.get("email")
        phone = attrs.get("phone_number")
        if not email and not phone:
            raise serializers.ValidationError("Either email or phone number is required.")

        if email and User.objects.filter(email=email.lower()).exists():
            raise serializers.ValidationError({"email": "This email is already registered."})

        if phone and User.objects.filter(phone_number=phone).exists():
            raise serializers.ValidationError({"phone_number": "This phone number is already registered."})

        password = attrs.get("password")
        confirm_password = attrs.get("confirm_password")
        if password != confirm_password:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        teacher = self.context.get("teacher")
        if not teacher and request:
            from apps.access_management.services import get_target_teacher
            teacher = get_target_teacher(request, raise_exception=False)
        if not teacher and validated_data.get("teacher_id"):
            from apps.teacher_dashboard.models import TeacherProfile
            teacher = (
                TeacherProfile.objects.filter(pk=validated_data["teacher_id"]).first()
                or TeacherProfile.objects.filter(user_id=validated_data["teacher_id"]).first()
            )

        email = validated_data.get("email") or None
        phone = validated_data.get("phone_number", "")
        password = validated_data.get("password")
        full_name = validated_data.get("full_name", "")
        is_active = validated_data.get("account_status")
        if is_active is None:
            is_active = validated_data.get("is_active", True)

        profile_pic = (request and request.FILES.get("profile_picture")) or validated_data.get("profile_picture")

        with transaction.atomic():
            user = User.objects.create_user(
                email=email,
                phone_number=phone,
                password=password,
                full_name=full_name,
                role=UserRole.MANAGER,
                is_active=is_active,
                is_staff=False,
                is_verified=True,
            )

            ManagerProfile.objects.create(
                user=user,
                full_name=full_name,
                phone_number=phone,
                profile_picture=profile_pic,
            )

            if teacher:
                TeacherAccess.objects.create(
                    grantee=user,
                    teacher=teacher,
                    granted_by=request.user if request else None,
                )

            matrix = validated_data.get("matrix")
            perms = validated_data.get("permissions")
            apply_manager_permissions(
                user,
                granted_by=request.user if request else None,
                matrix=matrix,
                permissions=perms,
            )

            if request and teacher:
                log_admin_activity(
                    request=request,
                    action="manager.created",
                    resource="Teacher Managers",
                    description=f"Teacher '{teacher.full_name or teacher.user.email}' created manager '{full_name or user.email}'.",
                    details={"manager_id": user.pk, "teacher_id": teacher.pk},
                )

        return user


class TeacherManagerUpdateSerializer(serializers.Serializer):
    """
    Serializer for updating a Manager's info and permission matrix (Figma #960:19720).
    """
    full_name = serializers.CharField(max_length=160, required=False, allow_blank=True, trim_whitespace=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=False, allow_blank=True, min_length=6)
    confirm_password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    profile_picture = serializers.ImageField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False, allow_null=True)
    account_status = serializers.BooleanField(required=False, allow_null=True)

    matrix = serializers.ListField(child=serializers.DictField(), required=False, allow_empty=True)
    permissions = serializers.ListField(child=serializers.CharField(max_length=100), required=False, allow_empty=True)

    def to_internal_value(self, data):
        import json
        if hasattr(data, "dict"):
            data = data.dict()
        elif hasattr(data, "copy"):
            data = data.copy()
        if isinstance(data.get("matrix"), str):
            try:
                data["matrix"] = json.loads(data["matrix"])
            except Exception:
                pass
        if isinstance(data.get("permissions"), str):
            try:
                data["permissions"] = json.loads(data["permissions"])
            except Exception:
                pass
        return super().to_internal_value(data)

    def validate(self, attrs):
        user_instance = self.context.get("manager_user")
        email = attrs.get("email")
        phone = attrs.get("phone_number")

        if email and user_instance:
            existing = User.objects.filter(email=email.lower()).exclude(pk=user_instance.pk)
            if existing.exists():
                raise serializers.ValidationError({"email": "This email is already in use by another account."})

        if phone and user_instance:
            existing = User.objects.filter(phone_number=phone).exclude(pk=user_instance.pk)
            if existing.exists():
                raise serializers.ValidationError({"phone_number": "This phone number is already in use."})

        password = attrs.get("password")
        confirm_password = attrs.get("confirm_password")
        if password:
            if not confirm_password:
                raise serializers.ValidationError({"confirm_password": "Confirm password is required."})
            if password != confirm_password:
                raise serializers.ValidationError({"confirm_password": "Passwords do not match."})

        return attrs

    def update(self, instance, validated_data):
        request = self.context.get("request")

        with transaction.atomic():
            if "full_name" in validated_data and validated_data["full_name"]:
                instance.full_name = validated_data["full_name"]
            if "email" in validated_data and validated_data["email"]:
                instance.email = validated_data["email"]
            if "phone_number" in validated_data:
                instance.phone_number = validated_data["phone_number"]
            if validated_data.get("password"):
                instance.set_password(validated_data["password"])

            account_status = validated_data.get("account_status")
            if account_status is not None:
                instance.is_active = account_status
            elif "is_active" in validated_data and validated_data["is_active"] is not None:
                instance.is_active = validated_data["is_active"]

            instance.save()

            mp, _ = ManagerProfile.objects.get_or_create(user=instance)
            if "full_name" in validated_data and validated_data["full_name"]:
                mp.full_name = validated_data["full_name"]
            if "phone_number" in validated_data:
                mp.phone_number = validated_data["phone_number"]
            profile_pic = (request and request.FILES.get("profile_picture")) or validated_data.get("profile_picture")
            if profile_pic:
                mp.profile_picture = profile_pic
            mp.save()

            if "matrix" in validated_data or "permissions" in validated_data:
                apply_manager_permissions(
                    instance,
                    granted_by=request.user if request else None,
                    matrix=validated_data.get("matrix"),
                    permissions=validated_data.get("permissions"),
                )

            if request:
                log_admin_activity(
                    request=request,
                    action="manager.updated",
                    resource="Teacher Managers",
                    description=f"Updated manager '{instance.get_full_name() or instance.email}'.",
                    details={"manager_id": instance.pk},
                )

        return instance


class TeacherManagerDetailSerializer(TeacherManagerCardSerializer):
    """
    Comprehensive serializer for the Add/Edit screen (Figma #960:19720).
    Returns basic information + full 9-resource permission matrix.
    """
    matrix = serializers.SerializerMethodField()

    class Meta(TeacherManagerCardSerializer.Meta):
        fields = (
            "id",
            "full_name",
            "email",
            "phone_number",
            "avatar",
            "is_active",
            "status",
            "date_joined",
            "teacher",
            "matrix",
        )

    def get_matrix(self, obj):
        
        return get_teacher_manager_permission_matrix(user=obj)

