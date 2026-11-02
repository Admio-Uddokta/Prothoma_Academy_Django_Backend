from datetime import timedelta

from django.db import IntegrityError
from django.db.models import Count
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.views import APIView

from django.db.models import Sum, IntegerField
from django.db.models.functions import Coalesce
from apps.student_dashboard.models import PointTransaction
from apps.authentication.models import AuthProvider, UserRole, OTP, PasswordResetSession, User
from apps.authentication.google import (
    GoogleOAuthConfigurationError,
    verify_google_id_token,
)
from apps.authentication.serializers import (
    StaffProfileSerializer,
    StudentLoginSerializer,
    StudentProfileSerializer,
    StudentRegisterSerializer,
    TeacherLoginSerializer,
    TeacherCourseSerializer,
    TeacherDirectoryListSerializer,
    TeacherProfileSerializer,
    TeacherRegisterSerializer,
)
from apps.authentication.sms import send_otp_sms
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
    msg_response,
)
from apps.authentication.utils.student import _student_issue_session_login
from apps.authentication.utils.teacher import (
    _apply_google_profile,
    _send_otp_for_user,
    forgot_password_email,
    send_verification_email,
)
from apps.student_dashboard.models import StudentDeviceSession, StudentProfile
from apps.teacher_dashboard.models import TeacherProfile


#=========================================#
#          For Teacher Dashboard          #
#=========================================#
class RegisterView(APIView):
    def post(self, request):
        serializer = TeacherRegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(serializer.errors, status.HTTP_400_BAD_REQUEST)
        user = serializer.save()
        channel = OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS
        channel_label = "email" if channel == OTP.CHANNEL_EMAIL else "phone number"
        code = generate_otp(user, channel=channel)
        sent, error_message = _send_otp_for_user(
            user, code, channel, user.phone_number if channel == OTP.CHANNEL_SMS else None
        )
        if not sent:
            user.delete()
            return api_error(error_message or f"Failed to send OTP to your {channel_label}.", status.HTTP_500_INTERNAL_SERVER_ERROR)
        return api_response(f"OTP sent to your {channel_label}. Please verify to complete registration.", status.HTTP_201_CREATED)


class VerifyOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp = request.data.get("otp")
        otp_type = request.data.get("otp_type", "register")
        if not contact or not otp:
            return api_error("Email/phone and OTP are required.", status.HTTP_400_BAD_REQUEST)
        user = _resolve_contact(contact)
        if not user:
            return api_error("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)
        if not can_attempt_otp(user, "verify"):
            return api_error("Too many invalid OTP attempts. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)
        try:
            otp_record = OTP.objects.get(user=user, code=otp, is_used=False, expires_at__gt=timezone.now())
        except OTP.DoesNotExist:
            return api_error("Invalid OTP.", status.HTTP_400_BAD_REQUEST)

        user.is_verified = True
        user.is_active = True
        user.save(update_fields=["is_verified", "is_active"])
        otp_record.is_used = True
        otp_record.save(update_fields=["is_used"])
        _clear_otp_limits(user, "verify", "send")

        if otp_type != "register":
            session = PasswordResetSession.objects.create(user=user, expires_at=timezone.now() + timedelta(minutes=15))
            return api_response("OTP verified successfully.", reset_token=str(session.token))
        return api_response("OTP verified successfully.", **get_tokens_for_user(user))


class ResendOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp_type = request.data.get("otp_type", "register")
        if not contact:
            return api_error("Email/phone is required.", status.HTTP_400_BAD_REQUEST)
        user = _resolve_contact(contact)
        if not user:
            return api_error("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)
        if user.is_verified and otp_type == "register":
            return api_error("User is already verified.", status.HTTP_400_BAD_REQUEST)
        if not can_attempt_otp(user, "send"):
            return api_error("Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        code = generate_otp(user, channel=OTP.CHANNEL_SMS if user.phone_number and not user.email else OTP.CHANNEL_EMAIL)
        sent = send_verification_email(user, code) if user.email else send_otp_sms(code, user.phone_number)
        if not sent:
            return api_error("Failed to send verification.", status.HTTP_500_INTERNAL_SERVER_ERROR)
        return api_response("A new OTP has been sent to your contact.")


class LoginView(APIView):
    def post(self, request):
        serializer = TeacherLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        user = serializer.validated_data["user"]
        try:
            TeacherProfile.objects.update_or_create(user=user)
        except IntegrityError:
            pass
        profile = getattr(user, "teacher_profile", None) or getattr(user, "profile", None)
        picture = profile.profile_picture.url if profile and getattr(profile, "profile_picture", None) else None
        return api_response(
            "Teacher login successful",
            user={
                "id": user.id,
                "email": user.email,
                "name": user.get_full_name(),
                "profile_picture": request.build_absolute_uri(picture) if picture and request else picture,
            },
            **get_tokens_for_user(user)
        )


class TeacherDirectoryView(APIView):
    """Public teacher directory: list profiles or retrieve one profile by ID."""

    def get(self, request, pk=None):
        from apps.teacher_dashboard.models import TeacherProfile
        profiles = TeacherProfile.objects.select_related("user").order_by("full_name", "id")
        if pk is not None:
            profile = profiles.filter(pk=pk).first()
            if not profile:
                return api_error("Teacher profile not found.", status.HTTP_404_NOT_FOUND)
            data = TeacherProfileSerializer(profile, context={"request": request}).data
            courses = profile.teacher_courses.filter(is_published=True).select_related(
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
                from apps.teacher_dashboard.models import TeacherProfile
                profile, _ = TeacherProfile.objects.get_or_create(user=user)
            serializer = TeacherProfileSerializer(profile, context={"request": request})
            return api_response("Teacher profile retrieved successfully", data=serializer.data)
        else:
            serializer = StaffProfileSerializer(user, context={"request": request})
            return api_response("Profile retrieved successfully", data=serializer.data)

    def put(self, request):
        return self._update(request, partial=False)

    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, partial=True):
        user = request.user
        from apps.monitor.models import ActivityLog
        from apps.monitor.utils import log_activity

        if user.role == UserRole.TEACHER:
            profile = getattr(user, "teacher_profile", None)
            if not profile:
                from apps.teacher_dashboard.models import TeacherProfile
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
                    title="Updated Profile Settings",
                    subtitle="Profile settings updated",
                    description=f"{user.get_full_name()} updated their profile settings.",
                )
                return api_response("Profile updated successfully", data=serializer.data)
            return api_error("Profile update failed.", status.HTTP_400_BAD_REQUEST, errors=serializer.errors)


class ChangePasswordView(APIView):
    """
    Unified Change Password view for Teacher, Manager, Admin, and Super Admin
    (Figma: Settings/ Password - teacher/manager/admin/superadmin #1130:3200).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        new_password = request.data.get("new_password")
        confirm_password = request.data.get("confirm_password") or request.data.get("confirm_new_password")

        if not new_password or not confirm_password:
            return api_error("New password and confirm password are required.", status.HTTP_400_BAD_REQUEST)
        if new_password != confirm_password:
            return api_error("New passwords do not match.", status.HTTP_400_BAD_REQUEST)
        if len(new_password) < 6:
            return api_error("Password must be at least 6 characters long.", status.HTTP_400_BAD_REQUEST)

        if user.has_usable_password():
            current_password = request.data.get("current_password") or request.data.get("old_password")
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
        from apps.monitor.models import ActivityLog
        from apps.monitor.utils import log_activity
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
         -> Sends verification OTP to the target email/phone.
      2. POST /api/settings/contact-otp/ with {"action": "verify", "field": "email"|"phone_number", "otp": "..."}
         -> Validates OTP, updates User and synced Profile (Teacher/Manager/Student).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        action = (request.data.get("action") or "send").lower().strip()
        return self._verify(request) if action == "verify" else self._send(request)

    def _send(self, request):
        field = (request.data.get("field") or "").strip().lower()
        value = (request.data.get("value") or "").strip()
        user = request.user

        if field not in ("email", "phone_number"):
            return api_error("Invalid field. Use 'email' or 'phone_number'.", status.HTTP_400_BAD_REQUEST)
        if not value:
            return api_error(f"A valid {field} value is required.", status.HTTP_400_BAD_REQUEST)

        current_val = (getattr(user, field) or "").strip()
        if current_val and current_val.lower() == value.lower():
            return api_error(f"This {field} is already associated with your account.", status.HTTP_400_BAD_REQUEST)

        # If updating an existing email/phone and user has usable password, require current password
        if current_val and user.has_usable_password():
            current_password = (request.data.get("current_password") or request.data.get("old_password") or "").strip()
            if not current_password:
                return api_error(f"Current password is required to change your existing {field}.", status.HTTP_400_BAD_REQUEST)
            if not user.check_password(current_password):
                return api_error("The current password you entered is incorrect.", status.HTTP_400_BAD_REQUEST)

        if not can_attempt_otp(user, "send"):
            return api_error("Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        if field == "email":
            value = User.objects.normalize_email(value).lower().strip()
            if User.objects.filter(email__iexact=value).exclude(pk=user.pk).exists():
                return api_error("This email is already in use by another account.", status.HTTP_400_BAD_REQUEST)
            channel = OTP.CHANNEL_EMAIL
            channel_label = "email address"
        else:
            normalized = value.replace(" ", "").replace("-", "").strip()
            if not (normalized.startswith("+") or normalized.isdigit()) or not (10 <= len(normalized) <= 15):
                return api_error("Enter a valid phone number (10 to 15 digits).", status.HTTP_400_BAD_REQUEST)
            if User.objects.filter(phone_number=normalized).exclude(pk=user.pk).exists():
                return api_error("This phone number is already in use by another account.", status.HTTP_400_BAD_REQUEST)
            value = normalized
            channel = OTP.CHANNEL_SMS
            channel_label = "phone number"

        code = generate_otp(user, channel=channel, pending_contact=value)
        if channel == OTP.CHANNEL_EMAIL:
            sent = send_verification_email(user, code, recipient=value)
        else:
            sent = send_otp_sms(code, value)

        if not sent:
            return api_error(f"Could not send OTP to your {channel_label}. Please try again later.", status.HTTP_500_INTERNAL_SERVER_ERROR)

        return api_response(
            f"A verification OTP has been sent to your {channel_label} ({value}).",
            data={"field": field, "target": value, "channel": channel},
        )

    def _verify(self, request):
        field = (request.data.get("field") or "").strip().lower()
        otp = (request.data.get("otp") or "").strip()
        user = request.user

        if field not in ("email", "phone_number"):
            return api_error("Invalid field. Use 'email' or 'phone_number'.", status.HTTP_400_BAD_REQUEST)
        if not otp:
            return api_error("Verification OTP code is required.", status.HTTP_400_BAD_REQUEST)

        if _is_otp_locked(user, "verify"):
            return api_error("Too many invalid OTP attempts. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        channel = OTP.CHANNEL_EMAIL if field == "email" else OTP.CHANNEL_SMS
        otp_record = OTP.objects.filter(
            user=user,
            code=otp,
            channel=channel,
            pending_contact__gt="",
            is_used=False,
            expires_at__gt=timezone.now(),
        ).first()

        if not otp_record:
            if not _register_otp_event(user, "verify"):
                return api_error("Too many invalid OTP attempts. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)
            return api_error("Invalid or expired OTP code.", status.HTTP_400_BAD_REQUEST)

        otp_record.is_used = True
        otp_record.save(update_fields=["is_used"])

        target_contact = otp_record.pending_contact
        if field == "email":
            user.email = target_contact
            user.save(update_fields=["email"])
        else:
            user.phone_number = target_contact
            user.save(update_fields=["phone_number"])

            # Synchronize phone with TeacherProfile / ManagerProfile / StudentProfile
            from apps.teacher_dashboard.models import TeacherProfile
            from apps.access_management.models import ManagerProfile
            from apps.student_dashboard.models import StudentProfile

            TeacherProfile.objects.filter(user=user).update(phone_number=target_contact)
            ManagerProfile.objects.filter(user=user).update(phone_number=target_contact)
            StudentProfile.objects.filter(user=user).update(phone_number=target_contact)

        user.is_verified = True
        user.save(update_fields=["is_verified"])
        _clear_otp_limits(user, "send", "verify")

        # Log security activity
        from apps.monitor.models import ActivityLog
        from apps.monitor.utils import log_activity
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
        sent = forgot_password_email(user, code) if user.email else send_otp_sms(code, user.phone_number)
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
        id_token = request.data.get("credential") or request.data.get("id_token")
        if not id_token:
            return api_error("Google credential is required.", status.HTTP_400_BAD_REQUEST)

        try:
            decoded_token = verify_google_id_token(id_token)
        except GoogleOAuthConfigurationError:
            return api_error("Google sign-in is not configured.", status.HTTP_503_SERVICE_UNAVAILABLE)
        except Exception:
            return api_error("Invalid Google credential.", status.HTTP_400_BAD_REQUEST)

        email = (decoded_token.get("email") or "").strip()
        google_id = (decoded_token.get("sub") or "").strip()
        if not email or not google_id:
            return api_error("Google account email or subject is missing.", status.HTTP_400_BAD_REQUEST)
        if decoded_token.get("email_verified") is not True:
            return api_error("The Google account email is not verified.", status.HTTP_400_BAD_REQUEST)

        full_name = (request.data.get("full_name") or decoded_token.get("name") or "").strip()
        address = (request.data.get("address") or decoded_token.get("address") or "").strip()
        profile_picture_url = (request.data.get("profile_picture_url") or decoded_token.get("picture") or "").strip()

        normalized_email = email.lower()
        user = User.objects.filter(google_id=google_id).first() or User.objects.filter(email__iexact=normalized_email).first()
        created = False
        if user is None:
            user = User.objects.create_user(
                email=normalized_email,
                phone_number="",
                full_name=full_name,
                role=UserRole.TEACHER,
                is_active=True,
                is_verified=True,
                auth_provider=AuthProvider.GOOGLE,
                google_id=google_id,
            )
            user.set_unusable_password()
            user.save()
            created = True
        else:
            if user.role not in (UserRole.TEACHER,):
                return api_error("This account is not registered as a teacher.", status.HTTP_400_BAD_REQUEST)
            if user.google_id and user.google_id != google_id:
                return api_error("This email is already linked to another Google account.", status.HTTP_400_BAD_REQUEST)
            update_fields = []
            if not user.is_active:
                user.is_active = True
                update_fields.append("is_active")
            if not user.is_verified:
                user.is_verified = True
                update_fields.append("is_verified")
            if user.google_id != google_id:
                user.google_id = google_id
                update_fields.append("google_id")
            if user.auth_provider != AuthProvider.GOOGLE:
                user.auth_provider = AuthProvider.GOOGLE
                update_fields.append("auth_provider")
            if update_fields:
                user.save(update_fields=update_fields)

        try:
            profile, _ = TeacherProfile.objects.update_or_create(
                user=user,
                defaults={
                    "full_name": full_name or user.full_name,
                    "phone_number": user.phone_number,
                    "address": address,
                },
            )
            _apply_google_profile(
                user,
                profile,
                full_name=full_name or user.full_name,
                address=address,
                profile_picture_url=profile_picture_url,
            )
        except IntegrityError:
            pass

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



#=========================================#
#          For Student Dashboard          #
#=========================================#

class StudentRegisterView(APIView):
    def post(self, request):
        serializer = StudentRegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.save()
        channel = OTP.CHANNEL_SMS if user.phone_number and not user.email else OTP.CHANNEL_EMAIL
        code = generate_otp(user, channel=channel)
        sent, error_message = _send_otp_for_user(
            user, code, channel, user.phone_number if channel == OTP.CHANNEL_SMS else None
        )
        if not sent:
            user.delete()
            return msg_response(error_message or "We could not send the OTP. Please try again.", status.HTTP_500_INTERNAL_SERVER_ERROR)

        return msg_response("OTP sent to your contact. Please verify to complete registration.", status.HTTP_201_CREATED)


class StudentVerifyOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp = request.data.get("otp")
        otp_type = request.data.get("otp_type", "register")

        if not contact or not otp:
            return msg_response("Email/phone and OTP are required.", status.HTTP_400_BAD_REQUEST)
        user = _resolve_contact(contact)
        if not user:
            return msg_response("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)
        if _is_otp_locked(user, "verify"):
            return msg_response("Too many invalid OTP attempts. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        try:
            otp_record = OTP.objects.get(user=user, code=otp, is_used=False, expires_at__gt=timezone.now())
        except OTP.DoesNotExist:
            if not _register_otp_event(user, "verify"):
                return msg_response("Too many invalid OTP attempts. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)
            return msg_response("Invalid OTP.", status.HTTP_400_BAD_REQUEST)

        user.is_verified = True
        user.is_active = True
        user.save(update_fields=["is_verified", "is_active"])
        otp_record.is_used = True
        otp_record.save(update_fields=["is_used"])
        _clear_otp_limits(user, "verify", "send")

        if otp_type != "register":
            session = PasswordResetSession.objects.create(user=user, expires_at=timezone.now() + timedelta(minutes=15))
            return msg_response("OTP verified successfully.", reset_token=str(session.token))

        return msg_response("OTP verified successfully.", **get_tokens_for_user(user))


class StudentResendOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp_type = request.data.get("otp_type")

        if not contact:
            return msg_response("Email/phone is required.", status.HTTP_400_BAD_REQUEST)
        if otp_type not in ["register", "forgot_password"]:
            return msg_response("Invalid OTP type.", status.HTTP_400_BAD_REQUEST)
        user = _resolve_contact(contact)
        if not user:
            return msg_response("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)
        if user.is_verified and otp_type == "register":
            return msg_response("User is already verified.", status.HTTP_400_BAD_REQUEST)
        if not can_attempt_otp(user, "send"):
            return msg_response("Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        code = generate_otp(user, channel=OTP.CHANNEL_SMS if user.phone_number and not user.email else OTP.CHANNEL_EMAIL)
        sent = send_verification_email(user, code) if user.email else send_otp_sms(code, user.phone_number)
        if not sent:
            return msg_response("Failed to send verification.", status.HTTP_500_INTERNAL_SERVER_ERROR)
        return msg_response("A new OTP has been sent to your contact.")


class StudentLoginView(APIView):
    def post(self, request):
        serializer = StudentLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        return _student_issue_session_login(request, serializer.validated_data["user"])


class StudentGoogleOAuthLoginView(APIView):
    def post(self, request):
        id_token = request.data.get("credential") or request.data.get("id_token")
        if not id_token:
            return msg_response("Google credential is required.", status.HTTP_400_BAD_REQUEST)

        try:
            decoded_token = verify_google_id_token(id_token)
        except GoogleOAuthConfigurationError:
            return msg_response("Google sign-in is not configured.", status.HTTP_503_SERVICE_UNAVAILABLE)
        except Exception:
            return msg_response("Invalid Google credential.", status.HTTP_400_BAD_REQUEST)

        email = (decoded_token.get("email") or "").strip()
        google_id = (decoded_token.get("sub") or "").strip()
        if not email or not google_id:
            return msg_response("Google account email or subject is missing.", status.HTTP_400_BAD_REQUEST)
        if decoded_token.get("email_verified") is not True:
            return msg_response("The Google account email is not verified.", status.HTTP_400_BAD_REQUEST)

        full_name = (request.data.get("full_name") or decoded_token.get("name") or "").strip()
        profile_picture_url = (request.data.get("profile_picture_url") or decoded_token.get("picture") or "").strip()
        normalized_email = email.lower()

        user = User.objects.filter(google_id=google_id).first() or User.objects.filter(email__iexact=normalized_email).first()
        created = False
        if user is None:
            user = User.objects.create_user(
                email=normalized_email,
                phone_number="",
                full_name=full_name,
                role=UserRole.STUDENT,
                is_active=True,
                is_verified=True,
                auth_provider=AuthProvider.GOOGLE,
                google_id=google_id,
            )
            user.set_unusable_password()
            user.save()
            created = True
        else:
            if user.role not in (UserRole.STUDENT,):
                return msg_response("This account is not registered as a student.", status.HTTP_400_BAD_REQUEST)
            if user.google_id and user.google_id != google_id:
                return msg_response("This email is already linked to another Google account.", status.HTTP_400_BAD_REQUEST)

            update_fields = []
            if not user.is_active:
                user.is_active = True
                update_fields.append("is_active")
            if not user.is_verified:
                user.is_verified = True
                update_fields.append("is_verified")
            if user.google_id != google_id:
                user.google_id = google_id
                update_fields.append("google_id")
            if user.auth_provider != AuthProvider.GOOGLE:
                user.auth_provider = AuthProvider.GOOGLE
                update_fields.append("auth_provider")
            if update_fields:
                user.save(update_fields=update_fields)

        try:
            profile, _ = StudentProfile.objects.update_or_create(
                user=user,
                defaults={"full_name": full_name or user.full_name, "phone_number": user.phone_number},
            )
            _apply_google_profile(user, profile, full_name=full_name or user.full_name, profile_picture_url=profile_picture_url)
        except IntegrityError:
            pass

        return _student_issue_session_login(request, user, created=created)


class StudentForgotPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        if not contact:
            return msg_response("Email or phone number is required.", status.HTTP_400_BAD_REQUEST)

        user = _resolve_contact(contact)
        if not user:
            return msg_response("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)
        if not can_attempt_otp(user, "send"):
            return msg_response("Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        code = generate_otp(user, channel=OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS)
        sent = forgot_password_email(user, code) if user.email else send_otp_sms(code, user.phone_number)
        if not sent:
            return msg_response("Failed to send password reset OTP.", status.HTTP_500_INTERNAL_SERVER_ERROR)
        return msg_response("A password reset OTP has been sent to your contact.")


class StudentResetPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        reset_token = request.data.get("reset_token")
        new_password = request.data.get("password") or request.data.get("new_password")
        confirm_password = request.data.get("confirm_password")

        if not all([contact, reset_token, new_password, confirm_password]):
            return msg_response("All fields are required.", status.HTTP_400_BAD_REQUEST)
        if new_password != confirm_password:
            return msg_response("New passwords do not match.", status.HTTP_400_BAD_REQUEST)

        user = _resolve_contact(contact)
        if not user:
            return msg_response("User with this contact does not exist.", status.HTTP_404_NOT_FOUND)

        try:
            session = PasswordResetSession.objects.get(user=user, token=reset_token, is_used=False, expires_at__gt=timezone.now())
        except PasswordResetSession.DoesNotExist:
            return msg_response("Invalid reset token.", status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.save()
        session.is_used = True
        session.save(update_fields=["is_used"])
        return msg_response("Password reset successfully.")


class StudentChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        return Response({"is_google_login": user.auth_provider == 'google' or not user.has_usable_password()}, status=status.HTTP_200_OK)

    def post(self, request):
        user = request.user
        is_google = user.auth_provider == 'google' or not user.has_usable_password()
        current_pwd, new_pwd, confirm_pwd = request.data.get("current_password"), request.data.get("new_password"), request.data.get("confirm_password")

        if not new_pwd or not confirm_pwd:
            return msg_response("New password and confirm password are required.", status.HTTP_400_BAD_REQUEST)
        if not is_google and not current_pwd:
            return msg_response("Current password is required.", status.HTTP_400_BAD_REQUEST)
        if new_pwd != confirm_pwd:
            return msg_response("New passwords do not match.", status.HTTP_400_BAD_REQUEST)
        if not is_google and not user.check_password(current_pwd):
            return msg_response("Current password is incorrect.", status.HTTP_400_BAD_REQUEST)

        user.set_password(new_pwd)
        if is_google:
            user.auth_provider = AuthProvider.LOCAL
        user.save()
        return msg_response("Password changed successfully.")


class StudentLogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            refresh_token = request.data.get("refresh_token")
            if refresh_token:
                token = RefreshToken(refresh_token)
                token.blacklist()
                StudentDeviceSession.objects.filter(user=request.user, jti=token.get("jti")).update(
                    is_active=False,
                    revoked_at=timezone.now(),
                    revoked_reason="user_logout",
                )
        except Exception:
            pass
        return Response({"message": "Logout successful"}, status=status.HTTP_205_RESET_CONTENT)


class StudentActiveSessionView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        active = (
            StudentDeviceSession.objects.filter(
                user=request.user, is_active=True, expires_at__gt=timezone.now()
            )
            .order_by("-created_at")
            .first()
        )
        if not active:
            return Response({"data": None}, status=status.HTTP_200_OK)
        return Response({
            "data": {
                "id": active.id,
                "device": active.device_name or "Unknown device",
                "device_type": active.device_type,
                "user_agent": active.user_agent,
                "ip_address": active.ip_address,
                "last_seen": active.last_seen,
                "created_at": active.created_at,
                "expires_at": active.expires_at,
            }
        }, status=status.HTTP_200_OK)


class StudentProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_profile(self, user):
        profile = getattr(user, "student_profile", None)
        if profile is None and getattr(user, "role", None) == UserRole.STUDENT:
            try:
                profile, _ = StudentProfile.objects.update_or_create(user=user)
            except IntegrityError:
                profile = StudentProfile.objects.filter(user=user).first()
        return profile

    def get(self, request):
        profile = self._get_profile(request.user)
        if not profile:
            return msg_response("Student profile not found.", status.HTTP_404_NOT_FOUND)

        point = PointTransaction.objects.filter(user=request.user).aggregate(
            total=Coalesce(Sum("points"), 0, output_field=IntegerField())
        )["total"]

        data = StudentProfileSerializer(profile, context={"request": request}).data
        data["point"] = point
        return msg_response("Student profile retrieved successfully", data=data)

    def put(self, request):
        profile = self._get_profile(request.user)
        if not profile:
            return msg_response("Student profile not found.", status.HTTP_404_NOT_FOUND)

        req_email, req_phone = request.data.get("email"), request.data.get("phone_number")
        if req_email is not None and req_email.strip().lower() != (request.user.email or "").lower():
            return msg_response("Email cannot be changed here. Add a missing email through contact OTP verification.", status.HTTP_400_BAD_REQUEST)
        if req_phone is not None and req_phone.replace(" ", "").replace("-", "") != (request.user.phone_number or ""):
            return msg_response("Phone number cannot be changed here. Add a missing phone number through contact OTP verification.", status.HTTP_400_BAD_REQUEST)

        serializer = StudentProfileSerializer(profile, data=request.data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return msg_response("Student profile updated successfully", data=serializer.data)


class StudentContactOTPView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        action = (request.data.get("action") or "send").lower()
        return self._verify(request) if action == "verify" else self._send(request)

    def _send(self, request):
        field = request.data.get("field")
        value = (request.data.get("value") or "").strip()
        if field not in ("email", "phone_number"):
            return msg_response("Invalid field. Use 'email' or 'phone_number'.", status.HTTP_400_BAD_REQUEST)
        if not value:
            return msg_response("A value is required.", status.HTTP_400_BAD_REQUEST)

        user = request.user
        if (getattr(user, field) or "").strip():
            return msg_response(f"Your {field} is already set and cannot be changed.", status.HTTP_400_BAD_REQUEST)

        if not can_attempt_otp(user, "send"):
            return msg_response("Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        if field == "email":
            value = User.objects.normalize_email(value)
            if User.objects.filter(email=value).exclude(pk=user.pk).exists():
                return msg_response("This email is already in use.", status.HTTP_400_BAD_REQUEST)
            channel = OTP.CHANNEL_EMAIL
            user.email = value
        else:
            normalized = value.replace(" ", "").replace("-", "")
            if not (normalized.startswith("+") or normalized.isdigit()) or not (10 <= len(normalized) <= 15):
                return msg_response("Enter a valid phone number.", status.HTTP_400_BAD_REQUEST)
            if User.objects.filter(phone_number=normalized).exclude(pk=user.pk).exists():
                return msg_response("This phone number is already in use.", status.HTTP_400_BAD_REQUEST)
            value = normalized
            channel = OTP.CHANNEL_SMS

        code = generate_otp(user, channel=channel, pending_contact=value)
        sent = send_verification_email(user, code, recipient=value) if channel == OTP.CHANNEL_EMAIL else send_otp_sms(code, value)
        if not sent:
            return msg_response("Could not send the OTP. Please try again later.", status.HTTP_400_BAD_REQUEST)
        return msg_response(f"OTP sent to your {field}. Verify to confirm.")

    def _verify(self, request):
        field = request.data.get("field")
        otp = request.data.get("otp")
        if field not in ("email", "phone_number"):
            return msg_response("Invalid field. Use 'email' or 'phone_number'.", status.HTTP_400_BAD_REQUEST)
        if not otp:
            return msg_response("OTP is required.", status.HTTP_400_BAD_REQUEST)

        user = request.user
        if _is_otp_locked(user, "verify"):
            return msg_response("Too many invalid OTP attempts. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)

        try:
            otp_record = OTP.objects.get(
                user=user,
                code=otp,
                channel=(OTP.CHANNEL_EMAIL if field == "email" else OTP.CHANNEL_SMS),
                pending_contact__gt="",
                is_used=False,
                expires_at__gt=timezone.now(),
            )
        except OTP.DoesNotExist:
            if not _register_otp_event(user, "verify"):
                return msg_response("Too many invalid OTP attempts. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS)
            return msg_response("Invalid or expired OTP.", status.HTTP_400_BAD_REQUEST)

        otp_record.is_used = True
        otp_record.save(update_fields=["is_used"])
        if field == "email":
            user.email = otp_record.pending_contact
            user.save(update_fields=["email"])
        else:
            user.phone_number = otp_record.pending_contact
            user.save(update_fields=["phone_number"])
            StudentProfile.objects.filter(user=user).update(phone_number=otp_record.pending_contact)
        user.is_verified = True
        user.save(update_fields=["is_verified"])
        _clear_otp_limits(user, "send", "verify")

        return msg_response(f"Your {field} has been verified successfully.", email=user.email, phone_number=user.phone_number)

