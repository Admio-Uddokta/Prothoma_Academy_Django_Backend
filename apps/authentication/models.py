from django.db import models
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
import uuid
from django.conf import settings


class UserManager(BaseUserManager):
    def create_user(self, email=None, password=None, **extra_fields):
        if not email and not extra_fields.get("phone_number"):
            raise ValueError("Either email or phone_number is required")
        if email:
            email = self.normalize_email(email)
        extra_fields.setdefault("is_active", False)
        user = self.model(email=email or None, **extra_fields)
        user.set_password(password)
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
    username = models.CharField(max_length=150, unique=True, null=True, blank=True, editable=False)
    email = models.EmailField(unique=True, blank=True, null=True)
    full_name = models.CharField(max_length=160, blank=True, default="")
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
        if not self.username:
            self.username = self.email or self.phone_number or None
        super().save(*args, **kwargs)

    def get_full_name(self):
        return (self.full_name or "").strip() or self.email or self.phone_number or "User"

    def get_short_name(self):
        return (self.full_name or "").strip() or self.email or self.phone_number or "User"

    def clean(self):
        if not self.email and not self.phone_number:
            from django.core.exceptions import ValidationError
            raise ValidationError("Provide at least an email address or a phone number.")

    @property
    def profile(self):
        profile = None
        if self.role == UserRole.TEACHER:
            profile = getattr(self, "teacher_profile", None)
        elif self.role == UserRole.STUDENT:
            profile = getattr(self, "student_profile", None)

        if profile is None:
            profile = getattr(self, "legacy_profile", None)
        return profile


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


class Profile(models.Model):
    """Shared account profile for fields not specific to teachers or students."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="legacy_profile")
    avatar = models.ImageField(upload_to="avatars/", null=True, blank=True)
    bio = models.TextField(blank=True, default="")
    date_of_birth = models.DateField(null=True, blank=True)
    address_line = models.CharField(max_length=255, blank=True, default="")
    district = models.CharField(max_length=100, blank=True, default="")
    institution = models.CharField(max_length=150, blank=True, default="")
    class_level = models.CharField(max_length=50, blank=True, default="")

    def __str__(self):
        return f"Profile<{self.user}>"


class UserStreak(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="streak")
    current_streak_days = models.PositiveIntegerField(default=0)
    longest_streak_days = models.PositiveIntegerField(default=0)
    last_active_date = models.DateField(null=True, blank=True)


class Badge(models.Model):
    name = models.CharField(max_length=100)
    icon = models.CharField(max_length=100, blank=True, default="")
    description = models.CharField(max_length=255, blank=True, default="")

    def __str__(self):
        return self.name


class UserBadge(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="badges")
    badge = models.ForeignKey(Badge, on_delete=models.CASCADE, related_name="users")
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "badge"], name="uniq_user_badge"),
        ]
