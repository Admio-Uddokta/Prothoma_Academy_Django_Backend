from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError
from django.utils import timezone
from rest_framework import serializers

from apps.authentication.models import OTP, PasswordResetSession, UserRole
from apps.courses.models import Course
from apps.student_dashboard.models import StudentProfile
from apps.teacher_dashboard.models import TeacherProfile

User = get_user_model()


class _PhoneMixin:
    @staticmethod
    def _is_phone(value: str) -> bool:
        normalized = value.replace(" ", "").replace("-", "")
        if normalized.startswith("+"):
            normalized = normalized[1:]
        return normalized.isdigit() and 10 <= len(normalized) <= 15


class TeacherRegisterSerializer(_PhoneMixin, serializers.Serializer):
    email_or_phone = serializers.CharField()
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)
    full_name = serializers.CharField()
    

    def validate_email_or_phone(self, value):
        if self._is_phone(value):
            normalized = value.replace(" ", "").replace("-", "")
            if User.objects.filter(phone_number=normalized).exists():
                raise serializers.ValidationError("Phone number is already in use")
            return value
        if User.objects.filter(email=value.lower()).exists():
            raise serializers.ValidationError("Email is already in use")
        return value.lower()

    def validate(self, attrs):
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match"})
        return attrs

    def create(self, validated_data):
        validated_data.pop("confirm_password")
        contact = validated_data.pop("email_or_phone")
        if self._is_phone(contact):
            normalized = contact.replace(" ", "").replace("-", "")
            user = User.objects.create_user(phone_number=normalized, password=validated_data["password"], full_name=validated_data["full_name"], role=UserRole.TEACHER)
        else:
            user = User.objects.create_user(email=contact.lower(), password=validated_data["password"], full_name=validated_data["full_name"], role=UserRole.TEACHER)
        try:
            TeacherProfile.objects.update_or_create(
                user=user,
                defaults={
                    "full_name": validated_data["full_name"].strip(),
                    "phone_number": user.phone_number or "",
                },
            )
        except IntegrityError:
            pass
        return user


class TeacherLoginSerializer(_PhoneMixin, serializers.Serializer):
    email_or_phone = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        contact = data.get("email_or_phone")
        password = data.get("password")
        user = authenticate(username=contact.replace(" ", "").replace("-", "") if self._is_phone(contact) else contact.lower(), password=password)
        if not user:
            raise serializers.ValidationError({"detail": "Invalid credentials"})
        if user.role != UserRole.TEACHER and not user.is_staff:
            raise serializers.ValidationError({"detail": "Teacher account required"})
        if not user.is_active:
            raise serializers.ValidationError({"detail": "Account is inactive"})
        data["user"] = user
        return data


class TeacherProfileSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=False, allow_blank=True)
    is_admin = serializers.BooleanField(source="user.is_staff", read_only=True)
    has_usable_password = serializers.SerializerMethodField()
    auth_provider = serializers.CharField(source="user.auth_provider", read_only=True)
    current_password = serializers.CharField(required=False, write_only=True, allow_blank=True)
    old_password = serializers.CharField(required=False, write_only=True, allow_blank=True)
    current_email_otp = serializers.CharField(required=False, write_only=True, allow_blank=True)
    current_otp = serializers.CharField(required=False, write_only=True, allow_blank=True)
    profile_picture = serializers.ImageField(
        required=False,
        allow_null=True,
    )
    assigned_categories_count = serializers.SerializerMethodField()
    teacher_subject = serializers.ListField(
        child=serializers.CharField(max_length=120, trim_whitespace=True),
        required=False,
    )
    assigned_categories = serializers.PrimaryKeyRelatedField(
        many=True,
        read_only=True,
    )

    class Meta:
        model = TeacherProfile
        fields = (
            "id",
            "full_name",
            "email",
            "phone_number",
            "address",
            "bio",
            "quote",
            "profile_picture",
            "teacher_qualification",
            "teacher_institution",
            "teacher_subject",
            "teacher_experience_years",
            "assigned_categories",
            "assigned_categories_count",
            "is_admin",
            "has_usable_password",
            "auth_provider",
            "current_password",
            "old_password",
            "current_email_otp",
            "current_otp",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "is_admin",
            "assigned_categories",
            "assigned_categories_count",
            "created_at",
            "updated_at",
        )

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)

        # Map Figma frontend aliases to backend native fields
        if "institution_name" in mutable_data:
            val = mutable_data.pop("institution_name")
            if "teacher_institution" not in mutable_data:
                mutable_data["teacher_institution"] = val

        if "education" in mutable_data:
            val = mutable_data.pop("education")
            if "teacher_qualification" not in mutable_data:
                mutable_data["teacher_qualification"] = val

        if "experience_years" in mutable_data:
            val = mutable_data.pop("experience_years")
            if "teacher_experience_years" not in mutable_data:
                mutable_data["teacher_experience_years"] = val

        if "teaching_subject" in mutable_data:
            val = mutable_data.pop("teaching_subject")
            if "teacher_subject" not in mutable_data:
                mutable_data["teacher_subject"] = val

        if "old_password" in mutable_data:
            val = mutable_data.pop("old_password")
            if "current_password" not in mutable_data:
                mutable_data["current_password"] = val

        # Handle profile_picture upload vs string URL
        if "profile_picture" in mutable_data:
            pic_val = mutable_data["profile_picture"]
            if isinstance(pic_val, str) or pic_val is None:
                mutable_data.pop("profile_picture")

        if "avatar" in mutable_data and "profile_picture" not in mutable_data:
            mutable_data["profile_picture"] = mutable_data.pop("avatar")
        elif "avatar" in mutable_data:
            mutable_data.pop("avatar")

        if "profile_picture_file" in mutable_data and "profile_picture" not in mutable_data:
            mutable_data["profile_picture"] = mutable_data.pop("profile_picture_file")
        elif "profile_picture_file" in mutable_data:
            mutable_data.pop("profile_picture_file")

        # Normalize teacher_subject if string (e.g. JSON string or comma-separated from form-data)
        subj = mutable_data.get("teacher_subject")
        if isinstance(subj, str):
            subj = subj.strip()
            if subj.startswith("[") and subj.endswith("]"):
                import json
                try:
                    mutable_data["teacher_subject"] = json.loads(subj)
                except Exception:
                    mutable_data["teacher_subject"] = [s.strip().strip("'\"") for s in subj[1:-1].split(",") if s.strip()]
            elif "," in subj:
                mutable_data["teacher_subject"] = [s.strip() for s in subj.split(",") if s.strip()]
            elif subj:
                mutable_data["teacher_subject"] = [subj]
            else:
                mutable_data["teacher_subject"] = []

        return super().to_internal_value(mutable_data)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["email"] = getattr(instance.user, "email", "") or ""
        data["role"] = getattr(instance.user, "role", UserRole.TEACHER)

        request = self.context.get("request")
        picture = getattr(instance, "profile_picture", None)
        if picture and hasattr(picture, "url"):
            data["profile_picture"] = request.build_absolute_uri(picture.url) if request else picture.url
        else:
            data["profile_picture"] = None

        # Figma aliases for convenient frontend consumption:
        data["institution_name"] = instance.teacher_institution or ""
        data["education"] = instance.teacher_qualification or ""
        data["experience_years"] = instance.teacher_experience_years
        data["teaching_subject"] = instance.teacher_subject or []
        return data

    def get_has_usable_password(self, obj):
        return obj.user.has_usable_password()

    def get_assigned_categories_count(self, obj):
        return obj.assigned_categories.count()

    def validate(self, attrs):
        user = self.instance.user if self.instance else None
        if not user:
            return attrs

        new_email = attrs.get("email")
        new_phone = attrs.get("phone_number")
        current_password = (attrs.get("current_password") or attrs.get("old_password") or "").strip()
        current_email_otp = (attrs.get("current_email_otp") or attrs.get("current_otp") or "").strip()

        email_changed = False
        if new_email:
            new_email = User.objects.normalize_email(new_email).lower().strip()
            attrs["email"] = new_email
            current_email = (user.email or "").lower().strip()
            if new_email != current_email:
                if User.objects.filter(email__iexact=new_email).exclude(pk=user.pk).exists():
                    raise serializers.ValidationError({"email": "This email is already in use by another account."})
                email_changed = True

        phone_changed = False
        if new_phone is not None:
            normalized_phone = new_phone.replace(" ", "").replace("-", "").strip()
            attrs["phone_number"] = normalized_phone
            current_phone = (user.phone_number or "").replace(" ", "").replace("-", "").strip()
            if normalized_phone and normalized_phone != current_phone:
                if not (normalized_phone.startswith("+") or normalized_phone.isdigit()) or not (10 <= len(normalized_phone) <= 15):
                    raise serializers.ValidationError({"phone_number": "Enter a valid phone number (10 to 15 digits)."})
                if User.objects.filter(phone_number=normalized_phone).exclude(pk=user.pk).exists():
                    raise serializers.ValidationError({"phone_number": "This phone number is already in use by another account."})
                phone_changed = True

        if email_changed or phone_changed:
            if user.has_usable_password():
                if not current_password:
                    raise serializers.ValidationError({
                        "current_password": "Current password is required to change email or phone number."
                    })
                if not user.check_password(current_password):
                    raise serializers.ValidationError({
                        "current_password": "The current password you entered is incorrect."
                    })
            else:
                # User has unusable password (e.g. Google OAuth user or phone-registered teacher)
                if not current_email_otp:
                    raise serializers.ValidationError({
                        "current_email_otp": "A security OTP sent to your current email or phone is required to change email or phone number. Please request a security OTP first."
                    })
                otp_record = OTP.objects.filter(
                    user=user,
                    code=current_email_otp,
                    channel__in=[OTP.CHANNEL_EMAIL, OTP.CHANNEL_SMS],
                    is_used=False,
                    expires_at__gt=timezone.now(),
                ).first()
                if not otp_record:
                    raise serializers.ValidationError({
                        "current_email_otp": "Invalid or expired OTP."
                    })
                otp_record.is_used = True
                otp_record.save(update_fields=["is_used"])

        return attrs

    def update(self, instance, validated_data):
        profile_picture = validated_data.pop("profile_picture", None)
        validated_data.pop("profile_picture_file", None)
        validated_data.pop("current_password", None)
        validated_data.pop("old_password", None)
        validated_data.pop("current_email_otp", None)
        validated_data.pop("current_otp", None)

        # Discard write-only aliases if passed through
        validated_data.pop("institution_name", None)
        validated_data.pop("education", None)
        validated_data.pop("experience_years", None)
        validated_data.pop("teaching_subject", None)

        user = instance.user
        updated_user_fields = []

        new_email = validated_data.pop("email", None)
        if new_email and new_email != user.email:
            user.email = new_email
            updated_user_fields.append("email")

        new_phone = validated_data.get("phone_number")
        if new_phone is not None and new_phone != user.phone_number:
            user.phone_number = new_phone
            updated_user_fields.append("phone_number")

        if updated_user_fields:
            user.save(update_fields=updated_user_fields)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if profile_picture is not None:
            instance.profile_picture = profile_picture

        instance.save()
        return instance


class StaffProfileSerializer(serializers.ModelSerializer):
    """
    Serializer for Manager, Admin, and Super Admin profile settings
    (Figma: Settings - manager/admin/superadmin #1130:2890).
    """
    full_name = serializers.CharField(required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone_number = serializers.CharField(required=False, allow_blank=True)
    role = serializers.CharField(read_only=True)
    is_admin = serializers.BooleanField(source="is_staff", read_only=True)
    has_usable_password = serializers.SerializerMethodField()
    auth_provider = serializers.CharField(read_only=True)

    current_password = serializers.CharField(required=False, write_only=True, allow_blank=True)
    old_password = serializers.CharField(required=False, write_only=True, allow_blank=True)
    current_email_otp = serializers.CharField(required=False, write_only=True, allow_blank=True)
    current_otp = serializers.CharField(required=False, write_only=True, allow_blank=True)

    profile_picture = serializers.ImageField(
        required=False,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = (
            "id",
            "role",
            "full_name",
            "email",
            "phone_number",
            "profile_picture",
            "is_admin",
            "has_usable_password",
            "auth_provider",
            "current_password",
            "old_password",
            "current_email_otp",
            "current_otp",
            "date_joined",
        )
        read_only_fields = (
            "id",
            "role",
            "is_admin",
            "has_usable_password",
            "auth_provider",
            "date_joined",
        )

    def get_has_usable_password(self, obj):
        return obj.has_usable_password()

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, "copy") else dict(data)
        if "old_password" in mutable_data and "current_password" not in mutable_data:
            mutable_data["current_password"] = mutable_data.get("old_password")

        # Handle profile_picture
        if "profile_picture" in mutable_data:
            val = mutable_data["profile_picture"]
            if isinstance(val, str) or val is None:
                mutable_data.pop("profile_picture")

        if "avatar" in mutable_data and "profile_picture" not in mutable_data:
            mutable_data["profile_picture"] = mutable_data.pop("avatar")
        elif "avatar" in mutable_data:
            mutable_data.pop("avatar")

        if "profile_picture_file" in mutable_data and "profile_picture" not in mutable_data:
            mutable_data["profile_picture"] = mutable_data.pop("profile_picture_file")
        elif "profile_picture_file" in mutable_data:
            mutable_data.pop("profile_picture_file")

        return super().to_internal_value(mutable_data)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        mp = getattr(instance, "manager_profile", None)
        if mp and mp.profile_picture and hasattr(mp.profile_picture, "url"):
            data["profile_picture"] = request.build_absolute_uri(mp.profile_picture.url) if request else mp.profile_picture.url
        else:
            tp = getattr(instance, "teacher_profile", None)
            if tp and tp.profile_picture and hasattr(tp.profile_picture, "url"):
                data["profile_picture"] = request.build_absolute_uri(tp.profile_picture.url) if request else tp.profile_picture.url
            else:
                data["profile_picture"] = None
        return data

    def validate(self, attrs):
        user = self.instance
        if not user:
            return attrs

        new_email = attrs.get("email")
        new_phone = attrs.get("phone_number")
        current_password = (attrs.get("current_password") or attrs.get("old_password") or "").strip()
        current_email_otp = (attrs.get("current_email_otp") or attrs.get("current_otp") or "").strip()

        email_changed = False
        if new_email:
            new_email = User.objects.normalize_email(new_email).lower().strip()
            attrs["email"] = new_email
            current_email = (user.email or "").lower().strip()
            if new_email != current_email:
                if User.objects.filter(email__iexact=new_email).exclude(pk=user.pk).exists():
                    raise serializers.ValidationError({"email": "This email is already in use by another account."})
                email_changed = True

        phone_changed = False
        if new_phone is not None:
            normalized_phone = new_phone.replace(" ", "").replace("-", "").strip()
            attrs["phone_number"] = normalized_phone
            current_phone = (user.phone_number or "").replace(" ", "").replace("-", "").strip()
            if normalized_phone and normalized_phone != current_phone:
                if not (normalized_phone.startswith("+") or normalized_phone.isdigit()) or not (10 <= len(normalized_phone) <= 15):
                    raise serializers.ValidationError({"phone_number": "Enter a valid phone number (10 to 15 digits)."})
                if User.objects.filter(phone_number=normalized_phone).exclude(pk=user.pk).exists():
                    raise serializers.ValidationError({"phone_number": "This phone number is already in use by another account."})
                phone_changed = True

        if email_changed or phone_changed:
            if user.has_usable_password():
                if not current_password:
                    raise serializers.ValidationError({
                        "current_password": "Current password is required to change email or phone number."
                    })
                if not user.check_password(current_password):
                    raise serializers.ValidationError({
                        "current_password": "The current password you entered is incorrect."
                    })
            else:
                if not current_email_otp:
                    raise serializers.ValidationError({
                        "current_email_otp": "A security OTP sent to your current email or phone is required to change email or phone number."
                    })
                otp_record = OTP.objects.filter(
                    user=user,
                    code=current_email_otp,
                    channel__in=[OTP.CHANNEL_EMAIL, OTP.CHANNEL_SMS],
                    is_used=False,
                    expires_at__gt=timezone.now(),
                ).first()
                if not otp_record:
                    raise serializers.ValidationError({
                        "current_email_otp": "Invalid or expired OTP."
                    })
                otp_record.is_used = True
                otp_record.save(update_fields=["is_used"])

        return attrs

    def update(self, instance, validated_data):
        from apps.access_management.models import ManagerProfile

        profile_picture = validated_data.pop("profile_picture", None)
        validated_data.pop("profile_picture_file", None)
        validated_data.pop("current_password", None)
        validated_data.pop("old_password", None)
        validated_data.pop("current_email_otp", None)
        validated_data.pop("current_otp", None)

        updated_fields = []
        if "email" in validated_data and validated_data["email"] != instance.email:
            instance.email = validated_data["email"]
            updated_fields.append("email")

        if "phone_number" in validated_data and validated_data["phone_number"] != instance.phone_number:
            instance.phone_number = validated_data["phone_number"]
            updated_fields.append("phone_number")

        if updated_fields:
            instance.save(update_fields=updated_fields)

        full_name = validated_data.get("full_name")
        if full_name is not None:
            instance.full_name = full_name

        # Ensure ManagerProfile exists for profile_picture and phone/name metadata
        mp = getattr(instance, "manager_profile", None)
        if not mp:
            mp, _ = ManagerProfile.objects.get_or_create(
                user=instance,
                defaults={
                    "full_name": instance.full_name or "",
                    "phone_number": instance.phone_number or "",
                }
            )
        else:
            mp.full_name = instance.full_name or ""
            mp.phone_number = instance.phone_number or ""

        if profile_picture is not None:
            mp.profile_picture = profile_picture

        mp.save()
        return instance


class TeacherDirectoryListSerializer(serializers.ModelSerializer):
    """Minimal fields required to render a teacher directory card."""

    class Meta:
        model = TeacherProfile
        fields = ("id", "full_name", "profile_picture", "teacher_subject", "teacher_experience_years")


class TeacherCourseSerializer(serializers.ModelSerializer):
    cover_image_url = serializers.SerializerMethodField()
    category = serializers.SerializerMethodField()
    subcategory = serializers.SerializerMethodField()
    modules_count = serializers.IntegerField(read_only=True)
    cq_count = serializers.IntegerField(read_only=True)
    mcq_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Course
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "price",
            "cover_image_url",
            "category",
            "subcategory",
            "modules_count",
            "cq_count",
            "mcq_count",
        )

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return None
        request = self.context.get("request")
        return (
            request.build_absolute_uri(obj.cover_image.url)
            if request
            else obj.cover_image.url
        )

    def get_category(self, obj):
        category = obj.subcategory.category
        return {"id": category.id, "name": category.name}

    def get_subcategory(self, obj):
        return {"id": obj.subcategory.id, "name": obj.subcategory.name}


class StudentRegisterSerializer(_PhoneMixin, serializers.Serializer):
    full_name = serializers.CharField()
    email_or_phone = serializers.CharField()
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    def validate_email_or_phone(self, value):
        if self._is_phone(value):
            normalized = value.replace(" ", "").replace("-", "")
            if User.objects.filter(phone_number=normalized).exists():
                raise serializers.ValidationError("Phone number is already in use")
            return value
        if User.objects.filter(email=value.lower()).exists():
            raise serializers.ValidationError("Email is already in use")
        return value.lower()

    def validate(self, attrs):
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match"})
        return attrs

    def create(self, validated_data):
        validated_data.pop("confirm_password")
        contact = validated_data.pop("email_or_phone")
        if self._is_phone(contact):
            normalized = contact.replace(" ", "").replace("-", "")
            user = User.objects.create_user(phone_number=normalized, password=validated_data["password"], full_name=validated_data["full_name"], role=UserRole.STUDENT)
        else:
            user = User.objects.create_user(email=contact.lower(), password=validated_data["password"], full_name=validated_data["full_name"], role=UserRole.STUDENT)
        try:
            StudentProfile.objects.update_or_create(
                user=user,
                defaults={
                    "full_name": validated_data["full_name"].strip(),
                    "phone_number": user.phone_number or "",
                },
            )
        except IntegrityError:
            pass
        return user


class StudentLoginSerializer(_PhoneMixin, serializers.Serializer):
    email_or_phone = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        contact = data.get("email_or_phone")
        password = data.get("password")
        user = authenticate(username=contact.replace(" ", "").replace("-", "") if self._is_phone(contact) else contact.lower(), password=password)
        if not user:
            raise serializers.ValidationError({"detail": "Invalid credentials"})
        if user.role != UserRole.STUDENT and not user.is_superuser:
            raise serializers.ValidationError({"detail": "Student account required"})
        if not user.is_active:
            raise serializers.ValidationError({"detail": "Account is inactive"})
        data["user"] = user
        return data


class StudentProfileSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.CharField(required=False, allow_blank=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    profile_picture = serializers.ImageField(required=False, allow_null=True)
    profile_picture_url = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = StudentProfile
        fields = (
            "id",
            "email",
            "full_name",
            "phone_number",
            "address",
            "student_institution",
            "student_level",
            "student_group",
            "profile_picture",
            "profile_picture_url",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "email", "profile_picture_url", "created_at", "updated_at")

    def get_profile_picture_url(self, obj):
        if obj.profile_picture:
            request = self.context.get("request")
            url = obj.profile_picture.url
            return request.build_absolute_uri(url) if request else url
        return None

    def update(self, instance, validated_data):
        validated_data.pop("user", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance
