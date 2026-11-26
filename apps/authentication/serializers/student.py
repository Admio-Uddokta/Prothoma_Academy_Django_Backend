from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError
from rest_framework import serializers

from apps.authentication.models import UserRole
from apps.student_dashboard.models import StudentProfile
from .common import _PhoneMixin

User = get_user_model()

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
            user = User.objects.create_user(
                phone_number=normalized,
                password=validated_data["password"],
                full_name=validated_data["full_name"],
                role=UserRole.STUDENT,
                is_active=False,
                is_verified=False,
            )
        else:
            user = User.objects.create_user(
                email=contact.lower(),
                password=validated_data["password"],
                full_name=validated_data["full_name"],
                role=UserRole.STUDENT,
                is_active=False,
                is_verified=False,
            )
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

    def _validate_student_account(self, user):
        if user.role != UserRole.STUDENT and not user.is_superuser:
            raise serializers.ValidationError({"detail": "Student account required"})
        if not user.is_verified and not user.is_superuser:
            raise serializers.ValidationError({"detail": "Account is not verified. Please verify your OTP."})
        if not user.is_active:
            raise serializers.ValidationError({"detail": "Account is inactive"})

    def validate(self, data):
        contact = data.get("email_or_phone")
        password = data.get("password")
        is_phone = self._is_phone(contact)
        normalized_contact = contact.replace(" ", "").replace("-", "") if is_phone else contact.lower()

        user = authenticate(username=normalized_contact, password=password)
        if not user:
            candidate = (
                User.objects.filter(phone_number=normalized_contact).first()
                if is_phone
                else User.objects.filter(email__iexact=normalized_contact).first()
            )
            if candidate and candidate.check_password(password):
                self._validate_student_account(candidate)
            raise serializers.ValidationError({"detail": "Invalid credentials"})

        self._validate_student_account(user)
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
