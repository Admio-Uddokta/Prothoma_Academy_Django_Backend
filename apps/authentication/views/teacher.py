from datetime import timedelta

from django.db import IntegrityError
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.views import APIView

from apps.access_management.models import ManagerProfile
from apps.courses.models import Course
from apps.authentication.models import UserRole, OTP, PasswordResetSession, User
from apps.authentication.google import authenticate_google_user
from apps.authentication.serializers import (
    StaffProfileSerializer,
    TeacherCourseSerializer,
    TeacherDirectoryListSerializer,
    TeacherLoginSerializer,
    TeacherProfileSerializer,
    TeacherRegisterSerializer,
)
from apps.authentication.sms import send_otp_sms
import apps.authentication.views as auth_views
from apps.authentication.utils.common import (
    _clear_otp_limits,
    _is_otp_locked,
    _register_otp_event,
    _resolve_contact,
    api_error,
    api_response,
    can_attempt_otp,
    generate_otp,
    get_tokens_for_user,
)
from apps.authentication.utils.teacher import (
    _send_otp_for_user,
    forgot_password_email,
    send_verification_email,
)
from apps.monitor.models import ActivityLog
from apps.monitor.utils import log_activity
from apps.student_dashboard.models import StudentProfile
from apps.teacher_dashboard.models import TeacherProfile


class RegisterView(APIView):
    def post(self, request):
        serializer = TeacherRegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(serializer.errors, status.HTTP_400_BAD_REQUEST)
        user = serializer.save()
        channel = OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS
        code = generate_otp(user, channel=channel)
        sent, error_message = _send_otp_for_user(
            user, code, channel, user.phone_number if channel == OTP.CHANNEL_SMS else None
        )
        if not sent:
            user.delete()
            return api_error(error_message or "Could not send verification OTP. Please try again later.", status.HTTP_500_INTERNAL_SERVER_ERROR)

        return api_response(
            "Account registered successfully. An OTP has been sent for verification.",
            status_code=status.HTTP_201_CREATED,
            user_id=user.id,
            email=user.email,
            phone_number=user.phone_number,
            channel=channel,
        )


class VerifyOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone")
        code = request.data.get("code")
        otp_type = request.data.get("type", "register")
        if not contact or not code:
            return api_error("Both contact and OTP code are required.", status.HTTP_400_BAD_REQUEST)

        user = _resolve_contact(contact)
        if not user:
            return api_error("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)

        if _is_otp_locked(contact):
            return api_error("Account is locked due to too many failed attempts. Try again in 30 minutes.", status.HTTP_429_TOO_MANY_REQUESTS)

        if not can_attempt_otp(user, "verify"):
            return api_error("Too many failed attempts. Please wait 15 minutes before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        otp = OTP.objects.filter(user=user, code=code, is_used=False, expires_at__gt=timezone.now()).first()
        if not otp:
            _register_otp_event(contact)
            return api_error("Invalid or expired OTP code.", status.HTTP_400_BAD_REQUEST)

        otp.is_used = True
        otp.save(update_fields=["is_used"])
        _clear_otp_limits(user, "send", "verify")

        if otp_type == "register":
            user.is_verified = True
            user.save(update_fields=["is_verified"])
            return api_response("Account verified successfully.", **get_tokens_for_user(user))
        elif otp_type == "forgot_password":
            session = PasswordResetSession.objects.create(
                user=user,
                token=PasswordResetSession.generate_token(),
                expires_at=timezone.now() + timedelta(minutes=15),
            )
            return api_response("OTP verified successfully.", reset_token=session.token)
        return api_response("OTP verified successfully.")


class ResendOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone")
        otp_type = request.data.get("type", "register")
        if not contact:
            return api_error("Contact information is required.", status.HTTP_400_BAD_REQUEST)
        user = _resolve_contact(contact)
        if not user:
            return api_error("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)
        if user.is_verified and otp_type == "register":
            return api_error("User is already verified.", status.HTTP_400_BAD_REQUEST)
        if not can_attempt_otp(user, "send"):
            return api_error("Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        code = generate_otp(user, channel=OTP.CHANNEL_SMS if user.phone_number and not user.email else OTP.CHANNEL_EMAIL)
        sent = auth_views.send_verification_email(user, code) if user.email else auth_views.send_otp_sms(code, user.phone_number)
        if not sent:
            return api_error("Failed to send verification.", status.HTTP_500_INTERNAL_SERVER_ERROR)
        return api_response("A new OTP has been sent to your contact.")


class LoginView(APIView):
    def post(self, request):
        serializer = TeacherLoginSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return api_error(serializer.errors, status.HTTP_400_BAD_REQUEST)
        user = serializer.validated_data["user"]
        data = {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "phone_number": user.phone_number,
            "name": user.get_full_name(),
        }
        profile = getattr(user, "teacher_profile", None)
        if profile:
            data.update({
                "profile_picture": request.build_absolute_uri(profile.profile_picture.url) if profile.profile_picture else None,
                "bio": profile.bio,
                "institution": profile.institution,
                "designation": profile.designation,
                "preferred_level": profile.preferred_level,
                "preferred_group": profile.preferred_group,
            })
        return api_response("Login successful.", user=data, **get_tokens_for_user(user))


class TeacherDirectoryView(APIView):
    """Public teacher directory: list profiles or retrieve one profile by ID."""

    def get(self, request, pk=None):
        profiles = TeacherProfile.objects.select_related("user").order_by("full_name", "id")
        if pk is not None:
            profile = profiles.filter(pk=pk).first()
            if not profile:
                return api_error("Teacher profile not found.", status.HTTP_404_NOT_FOUND)
            data = TeacherProfileSerializer(profile, context={"request": request}).data
            courses = Course.objects.filter(
                Q(teacher=profile) | Q(teachers=profile), is_published=True
            ).distinct().select_related(
                "subcategory__category"
            ).annotate(
                modules_count=Count("modules", distinct=True),
                cq_count=Count("modules__cqs", distinct=True),
                mcq_count=Count("modules__course_mcqs", distinct=True),
            )
            data["courses"] = TeacherCourseSerializer(courses, many=True, context={"request": request}).data
            return api_response("Teacher profile retrieved successfully", data=data)

        serializer = TeacherDirectoryListSerializer(profiles, many=True, context={"request": request})
        return api_response("Teacher profiles retrieved successfully", data=serializer.data, count=len(serializer.data))


class SettingsProfileView(APIView):
    """
    Unified Settings Profile view for Teacher, Manager, Admin, and Super Admin
    (Figma: Settings - Teacher #1130:2545, Settings - manager/admin/superadmin #1130:2890).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if user.role == UserRole.TEACHER:
            profile = getattr(user, "teacher_profile", None)
            if not profile:
                profile, _ = TeacherProfile.objects.get_or_create(user=user)
            serializer = TeacherProfileSerializer(profile, context={"request": request})
            return api_response("Teacher profile retrieved successfully", data=serializer.data)
        else:
            serializer = StaffProfileSerializer(user, context={"request": request})
            return api_response("Profile retrieved successfully", data=serializer.data)

    def post(self, request):
        return self._update(request, partial=True)

    def put(self, request):
        return self._update(request, partial=False)

    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, partial=True):
        user = request.user

        if user.role == UserRole.TEACHER:
            profile = getattr(user, "teacher_profile", None)
            if not profile:
                profile, _ = TeacherProfile.objects.get_or_create(user=user)
            serializer = TeacherProfileSerializer(profile, data=request.data, partial=partial, context={"request": request})
            if serializer.is_valid():
                serializer.save()
                log_activity(
                    request=request,
                    actor=user,
                    actor_role=user.role,
                    category=ActivityLog.EventCategory.USER,
                    action="profile.updated",
                    title="Updated Teacher Profile",
                    subtitle="Profile settings updated",
                    description=f"{user.get_full_name()} updated their teacher profile settings.",
                )
                return api_response("Teacher profile updated successfully", data=serializer.data)
            return api_error("Teacher profile update failed.", status.HTTP_400_BAD_REQUEST, errors=serializer.errors)
        else:
            serializer = StaffProfileSerializer(user, data=request.data, partial=partial, context={"request": request})
            if serializer.is_valid():
                serializer.save()
                log_activity(
                    request=request,
                    actor=user,
                    actor_role=user.role,
                    category=ActivityLog.EventCategory.USER,
                    action="profile.updated",
                    title="Updated Profile",
                    subtitle="Profile settings updated",
                    description=f"{user.get_full_name()} updated their profile settings.",
                )
                return api_response("Profile updated successfully", data=serializer.data)
            return api_error("Profile update failed.", status.HTTP_400_BAD_REQUEST, errors=serializer.errors)


class ChangePasswordView(APIView):
    """
    Unified Change Password view for all roles
    (Teacher, Manager, Admin, Super Admin, Student).
    Figma: Settings - Teacher #1130:2545, Settings - manager/admin/superadmin #1130:2890.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        current_password = request.data.get("current_password") or request.data.get("old_password")
        new_password = request.data.get("new_password")
        confirm_password = request.data.get("confirm_password") or request.data.get("confirm_new_password")

        if not new_password or not confirm_password:
            return api_error("Both new_password and confirm_password are required.", status.HTTP_400_BAD_REQUEST)

        if new_password != confirm_password:
            return api_error("New passwords do not match.", status.HTTP_400_BAD_REQUEST)

        if len(new_password) < 8:
            return api_error("New password must be at least 8 characters long.", status.HTTP_400_BAD_REQUEST)

        if user.has_usable_password():
            if not current_password:
                return api_error("Current password is required.", status.HTTP_400_BAD_REQUEST)
            if not user.check_password(current_password):
                return api_error("Current password is incorrect.", status.HTTP_400_BAD_REQUEST)
        else:
            otp = (request.data.get("otp") or request.data.get("current_email_otp") or request.data.get("current_otp") or "").strip()
            if not otp:
                return api_error("A security OTP sent to your current email or phone is required to set a password. Please request a security OTP first.", status.HTTP_400_BAD_REQUEST)
            otp_record = OTP.objects.filter(
                user=user, code=otp, channel__in=[OTP.CHANNEL_EMAIL, OTP.CHANNEL_SMS], is_used=False, expires_at__gt=timezone.now()
            ).first()
            if not otp_record:
                return api_error("Invalid or expired OTP.", status.HTTP_400_BAD_REQUEST)
            otp_record.is_used = True
            otp_record.save(update_fields=["is_used"])

        user.set_password(new_password)
        user.save()

        # Log security activity in ActivityLog
        log_activity(
            request=request,
            actor=user,
            actor_role=user.role,
            category=ActivityLog.EventCategory.SECURITY,
            action="security.password_changed",
            title="Changed Account Password",
            subtitle="Security settings updated",
            description=f"{user.get_full_name()} updated their account password.",
        )

        return api_response("Password updated successfully.")


class SettingsContactOTPView(APIView):
    """
    Unified Contact OTP view to add or verify email and phone numbers for all roles
    (Teacher, Manager, Admin, Super Admin, Student).
    Figma: Settings - Teacher #1130:2545, Settings - manager/admin/superadmin #1130:2890.

    Flow:
      1. POST /api/settings/contact-otp/ with {"action": "send", "field": "email"|"phone_number", "value": "..."}
      2. POST /api/settings/contact-otp/ with {"action": "verify", "field": "email"|"phone_number", "code": "..."}
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        action = request.data.get("action", "send")
        field = request.data.get("field")

        if field not in ("email", "phone_number"):
            return api_error("Invalid contact field. Allowed: 'email' or 'phone_number'.", status.HTTP_400_BAD_REQUEST)

        if action == "send":
            return self._handle_send_otp(request, field)
        elif action == "verify":
            return self._handle_verify_otp(request, field)
        else:
            return api_error("Invalid action. Allowed: 'send' or 'verify'.", status.HTTP_400_BAD_REQUEST)

    def _handle_send_otp(self, request, field):
        user = request.user
        value = (request.data.get("value") or "").strip()

        if not value:
            current_val = getattr(user, field, None)
            if current_val:
                value = current_val
            else:
                return api_error(f"{field.replace('_', ' ').capitalize()} is required.", status.HTTP_400_BAD_REQUEST)

        if not can_attempt_otp(user, "send"):
            return api_error("Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        if field == "email":
            normalized = value.lower()
            if "@" not in normalized or "." not in normalized:
                return api_error("Enter a valid email address.", status.HTTP_400_BAD_REQUEST)
            if User.objects.filter(email=normalized).exclude(pk=user.pk).exists():
                return api_error("This email address is already in use by another account.", status.HTTP_400_BAD_REQUEST)
            value = normalized
            channel = OTP.CHANNEL_EMAIL
            channel_label = "email address"
        else:
            normalized = value.replace(" ", "").replace("-", "")
            if not normalized.startswith("+") and not (normalized.isdigit() and 10 <= len(normalized) <= 15):
                return api_error("Enter a valid phone number (10 to 15 digits).", status.HTTP_400_BAD_REQUEST)
            if User.objects.filter(phone_number=normalized).exclude(pk=user.pk).exists():
                return api_error("This phone number is already in use by another account.", status.HTTP_400_BAD_REQUEST)
            value = normalized
            channel = OTP.CHANNEL_SMS
            channel_label = "phone number"

        code = generate_otp(user, channel=channel, pending_contact=value)
        if channel == OTP.CHANNEL_EMAIL:
            sent = auth_views.send_verification_email(user, code, recipient=value)
        else:
            sent = auth_views.send_otp_sms(code, value)

        if not sent:
            return api_error(f"Could not send OTP to your {channel_label}. Please try again later.", status.HTTP_500_INTERNAL_SERVER_ERROR)

        return api_response(
            f"A verification OTP has been sent to your {channel_label} ({value}).",
            data={"field": field, "target": value, "channel": channel},
        )

    def _handle_verify_otp(self, request, field):
        user = request.user
        code = (request.data.get("code") or request.data.get("otp") or "").strip()

        if not code:
            return api_error("Verification code is required.", status.HTTP_400_BAD_REQUEST)

        if _is_otp_locked(user.email or user.phone_number or str(user.pk)):
            return api_error("Too many failed attempts. Try again later.", status.HTTP_429_TOO_MANY_REQUESTS)

        if not can_attempt_otp(user, "verify"):
            return api_error("Too many failed attempts. Please wait 15 minutes before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        channel = OTP.CHANNEL_EMAIL if field == "email" else OTP.CHANNEL_SMS
        otp = OTP.objects.filter(
            user=user,
            code=code,
            channel=channel,
            is_used=False,
            expires_at__gt=timezone.now(),
        ).first()

        if not otp:
            _register_otp_event(user.email or user.phone_number or str(user.pk))
            return api_error("Invalid or expired OTP code.", status.HTTP_400_BAD_REQUEST)

        target_contact = otp.pending_contact or (user.email if field == "email" else user.phone_number)
        otp.is_used = True
        otp.save(update_fields=["is_used"])

        if field == "email":
            user.email = target_contact
            user.save(update_fields=["email"])
        else:
            user.phone_number = target_contact
            user.save(update_fields=["phone_number"])

            TeacherProfile.objects.filter(user=user).update(phone_number=target_contact)
            ManagerProfile.objects.filter(user=user).update(phone_number=target_contact)
            StudentProfile.objects.filter(user=user).update(phone_number=target_contact)

        user.is_verified = True
        user.save(update_fields=["is_verified"])
        _clear_otp_limits(user, "send", "verify")

        log_activity(
            request=request,
            actor=user,
            actor_role=user.role,
            category=ActivityLog.EventCategory.SECURITY,
            action="security.contact_updated",
            title=f"Verified & Updated {field.replace('_', ' ').title()}",
            subtitle=f"Contact set to {target_contact}",
            description=f"{user.get_full_name()} verified and updated their {field.replace('_', ' ')}.",
        )

        return api_response(
            f"Your {field.replace('_', ' ')} has been verified and updated successfully.",
            data={
                "email": user.email,
                "phone_number": user.phone_number,
                "is_verified": user.is_verified,
            },
        )


class ForgotPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone")
        user = _resolve_contact(contact)
        if not user:
            return api_error("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)
        if not can_attempt_otp(user, "send"):
            return api_error("Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)
        code = generate_otp(user, channel=OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS)
        sent = forgot_password_email(user, code) if user.email else auth_views.send_otp_sms(code, user.phone_number)
        if not sent:
            return api_error("Failed to send password reset OTP.", status.HTTP_500_INTERNAL_SERVER_ERROR)
        return api_response("A password reset OTP has been sent to your contact.")


class ResetPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone")
        reset_token = request.data.get("reset_token")
        new_password = request.data.get("password")
        confirm_password = request.data.get("confirm_password")
        if not contact or not reset_token or not new_password or not confirm_password:
            return api_error("All fields are required.", status.HTTP_400_BAD_REQUEST)
        if new_password != confirm_password:
            return api_error("New passwords do not match.", status.HTTP_400_BAD_REQUEST)
        user = _resolve_contact(contact)
        if not user:
            return api_error("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)
        try:
            session = PasswordResetSession.objects.get(user=user, token=reset_token, is_used=False, expires_at__gt=timezone.now())
        except PasswordResetSession.DoesNotExist:
            return api_error("Invalid reset token.", status.HTTP_400_BAD_REQUEST)
        user.set_password(new_password)
        user.save()
        session.is_used = True
        session.save(update_fields=["is_used"])
        return api_response("Password reset successfully.")


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            refresh_token = request.data.get("refresh_token")
            if refresh_token:
                token = RefreshToken(refresh_token)
                token.blacklist()
        except Exception:
            pass
        return api_response("Logged out successfully.")


class TeacherGoogleOAuthLoginView(APIView):
    def post(self, request):
        user, created, error_msg, err_status = authenticate_google_user(
            request.data, expected_role=UserRole.TEACHER
        )
        if error_msg:
            return api_error(error_msg, err_status)

        profile = getattr(user, "teacher_profile", None) or getattr(user, "profile", None)
        picture = profile.profile_picture.url if profile and getattr(profile, "profile_picture", None) else None
        if picture and request is not None:
            picture = request.build_absolute_uri(picture)

        return api_response(
            "Google login successful",
            user={
                "id": user.id,
                "email": user.email,
                "name": user.get_full_name(),
                "role": user.role,
                "profile_picture": picture,
            },
            created=created,
            **get_tokens_for_user(user)
        )
