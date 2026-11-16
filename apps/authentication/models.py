from django.db import models
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.core.exceptions import ValidationError
import uuid
from django.conf import settings


class UserManager(BaseUserManager):
    def create_user(self, email=None, password=None, **extra_fields):
        full_name = extra_fields.pop("full_name", "")
        if not email and not extra_fields.get("phone_number"):
            raise ValueError("Either email or phone_number is required")
        if email:
            email = self.normalize_email(email)
        role = extra_fields.get("role", UserRole.STUDENT)
        default_is_active = role in (UserRole.STUDENT, UserRole.MANAGER)
        extra_fields.setdefault("is_active", default_is_active)
        user = self.model(email=email or None, **extra_fields)
        user.set_password(password)
        user._initial_full_name = full_name
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("role", UserRole.SUPER_ADMIN)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email, password, **extra_fields)


class UserRole(models.TextChoices):
    SUPER_ADMIN = "super_admin", "Super Admin"
    ADMIN = "admin", "Admin"
    TEACHER = "teacher", "Teacher"
    MANAGER = "manager", "Manager"
    STUDENT = "student", "Student"


class AuthProvider(models.TextChoices):
    LOCAL = "local", "Email/Phone + Password"
    GOOGLE = "google", "Google"


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True, blank=True, null=True)
    role = models.CharField(max_length=20, choices=UserRole.choices, default=UserRole.STUDENT)
    phone_number = models.CharField(max_length=20, blank=True, default="")
    is_active = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)
    auth_provider = models.CharField(max_length=20, choices=AuthProvider.choices, default=AuthProvider.LOCAL)
    google_id = models.CharField(max_length=255, unique=True, null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    EMAIL_FIELD = "email"

    class Meta:
        ordering = ["-date_joined"]

    def __str__(self):
        return self.email or self.phone_number or f"User {self.pk}"

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        super().save(*args, **kwargs)
        if not is_new:
            try:
                sp = getattr(self, "student_profile", None)
                if sp and sp.phone_number != self.phone_number:
                    type(sp).objects.filter(pk=sp.pk).update(phone_number=self.phone_number)
            except Exception:
                pass

            try:
                tp = getattr(self, "teacher_profile", None)
                if tp and tp.phone_number != self.phone_number:
                    type(tp).objects.filter(pk=tp.pk).update(phone_number=self.phone_number)
            except Exception:
                pass

            try:
                mp = getattr(self, "manager_profile", None)
                if mp and mp.phone_number != self.phone_number:
                    type(mp).objects.filter(pk=mp.pk).update(phone_number=self.phone_number)
            except Exception:
                pass

    @property
    def full_name(self):
        profile = self.profile
        if profile:
            return getattr(profile, "full_name", "") or ""
        return getattr(self, "_initial_full_name", "") or ""

    @full_name.setter
    def full_name(self, value):
        self._initial_full_name = value
        profile = self.profile
        if profile:
            profile.full_name = value
            if profile.pk:
                type(profile).objects.filter(pk=profile.pk).update(full_name=value)

    def get_full_name(self):
        return (self.full_name or "").strip() or self.email or self.phone_number or "User"

    def get_short_name(self):
        return (self.full_name or "").strip() or self.email or self.phone_number or "User"

    def clean(self):
        super().clean()
        if not self.email and not self.phone_number:
            raise ValidationError("Provide at least an email address or a phone number.")

    @property
    def profile(self):
        if self.role == UserRole.TEACHER:
            return getattr(self, "teacher_profile", None)
        elif self.role == UserRole.STUDENT:
            return getattr(self, "student_profile", None)
        elif self.role == UserRole.MANAGER:
            return getattr(self, "manager_profile", None)
        return (
            getattr(self, "manager_profile", None)
            or getattr(self, "teacher_profile", None)
            or getattr(self, "student_profile", None)
        )


class OTP(models.Model):
    CHANNEL_EMAIL = "email"
    CHANNEL_SMS = "sms"
    CHANNEL_CHOICES = [
        (CHANNEL_EMAIL, "Email"),
        (CHANNEL_SMS, "SMS"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="otps")
    code = models.CharField(max_length=6)
    channel = models.CharField(max_length=10, choices=CHANNEL_CHOICES, default=CHANNEL_EMAIL)
    pending_contact = models.CharField(max_length=254, blank=True, default="")
    is_used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "is_used", "expires_at"]),
        ]

    def __str__(self):
        return f"OTP for {self.user.get_full_name()} via {self.channel} - {self.code}"


class PasswordResetSession(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    token = models.UUIDField(default=uuid.uuid4, unique=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)


class UserStreak(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="streak")
    current_streak_days = models.PositiveIntegerField(default=0)
    longest_streak_days = models.PositiveIntegerField(default=0)
    last_active_date = models.DateField(null=True, blank=True)
    current_login_streak_days = models.PositiveIntegerField(default=0)
    longest_login_streak_days = models.PositiveIntegerField(default=0)
    last_login_date = models.DateField(null=True, blank=True)
