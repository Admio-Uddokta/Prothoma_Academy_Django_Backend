from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError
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
    address = serializers.CharField(required=False, allow_blank=True, default="")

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
        address = (validated_data.pop("address", "") or "").strip()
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
                    "address": address,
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
    email = serializers.EmailField(source="user.email", read_only=True)
    is_admin = serializers.BooleanField(source="user.is_staff", read_only=True)
    profile_picture = serializers.SerializerMethodField()
    profile_picture_file = serializers.ImageField(
        required=False,
        allow_null=True,
        write_only=True,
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
            "profile_picture_file",
            "teacher_qualification",
            "teacher_institution",
            "teacher_subject",
            "teacher_experience_years",
            "assigned_categories",
            "assigned_categories_count",
            "is_admin",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("email", "is_admin", "profile_picture")

    def get_profile_picture(self, obj):
        request = self.context.get("request")
        picture = getattr(obj, "profile_picture", None)
        return request.build_absolute_uri(picture.url) if request and picture else (picture.url if picture else None)

    def get_assigned_categories_count(self, obj):
        return obj.assigned_categories.count()

    def update(self, instance, validated_data):
        profile_picture_file = validated_data.pop("profile_picture_file", None)

        user_data = validated_data.pop("user", {})
        user = instance.user

        if "full_name" in user_data and user_data["full_name"] != user.full_name:
            user.full_name = user_data["full_name"]
        if "phone_number" in user_data and user_data["phone_number"] != user.phone_number:
            user.phone_number = user_data["phone_number"]
        if user_data:
            user.save(update_fields=["full_name", "phone_number"])

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if profile_picture_file is not None:
            instance.profile_picture = profile_picture_file

        instance.save()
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
    full_name = serializers.CharField(source="user.full_name")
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
        user_data = validated_data.pop("user", {})
        user = instance.user
        if "full_name" in user_data and user_data["full_name"] != user.full_name:
            user.full_name = user_data["full_name"]
        if user_data:
            user.save(update_fields=["full_name"])

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance
