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
from apps.access_management.approval_views import create_approval, approval_payload
from apps.access_management.common import _paginate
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
from apps.authentication.utils.common import (
    _clear_otp_limits,
    _is_otp_locked,
    _register_otp_event,
    _resolve_contact,
    get_valid_otp,
    api_error,
    api_response,
    can_attempt_otp,
    get_tokens_for_user,
    reset_password_with_token,
)
from apps.authentication.utils.teacher import (
    send_user_otp,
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
        profile = getattr(user, "teacher_profile", None)
        if profile:
            profile.is_active = False
            profile.save(update_fields=["is_active", "updated_at"])
        channel = OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS
        sent, error_message = send_user_otp(
            user,
            channel=channel,
            destination=user.phone_number if channel == OTP.CHANNEL_SMS else None,
            enforce_rate_limit=True,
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

        otp = get_valid_otp(user, code)
        if not otp:
            _register_otp_event(contact)
            return api_error("Invalid or expired OTP code.", status.HTTP_400_BAD_REQUEST)

        otp.is_used = True
        otp.save(update_fields=["is_used"])
        _clear_otp_limits(user, "send", "verify")

        if otp_type == "register":
            user.is_verified = True
            user.save(update_fields=["is_verified"])
            if user.role == UserRole.TEACHER:
                create_approval(request, "teacher_signup", "create", {"full_name": user.get_full_name()}, submitted_by=user)
                return api_response("Account verified. Teacher access is pending Prothoma super admin approval.", approval_required=True)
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

        channel = OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS
        sent, _ = send_user_otp(user, channel=channel)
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
        return Response({
            "status": True,
            "success": True,
            "message": "Login successful.",
            "data": {
                "user": data,
                **get_tokens_for_user(user),
            },
        }, status=status.HTTP_200_OK)


class TeacherDirectoryView(APIView):
    """Public teacher directory: list profiles or retrieve one profile by ID."""

    def get(self, request, pk=None):
        profiles = TeacherProfile.objects.filter(is_active=True, user__is_verified=True).select_related("user").order_by("full_name", "id")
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

        items, pagination = _paginate(request, profiles, default_limit=15)
        serializer = TeacherDirectoryListSerializer(items, many=True, context={"request": request})
        return Response({
            "success": True,
            "message": "Teacher profiles retrieved successfully",
            "data": serializer.data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)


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
                try:
                    payload = approval_payload(request.data)
                except ValueError as exc:
                    return api_error(str(exc), status.HTTP_400_BAD_REQUEST)
                allowed_fields = {"full_name", "address", "bio", "quote", "teacher_qualification", "teacher_institution", "teacher_subject", "teacher_experience_years", "institution_name", "education", "experience_years", "teaching_subject"}
                payload = {key: value for key, value in payload.items() if key in allowed_fields}
                approval = create_approval(request, "teacher_profile", "update", payload, profile.pk)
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
                return api_response("Teacher profile update sent for Prothoma super admin approval.", data={"approval_id": approval.pk, "status": approval.status, "submitted_profile": payload})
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

        sent, _ = send_user_otp(
            user,
            channel=channel,
            destination=value,
            pending_contact=value,
        )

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
        otp = get_valid_otp(user, code, channel=channel)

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
        channel = OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS
        sent, _ = send_user_otp(user, purpose="password_reset", channel=channel)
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
        if not reset_password_with_token(user, reset_token, new_password):
            return api_error("Invalid reset token.", status.HTTP_400_BAD_REQUEST)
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
        if created and user.role == UserRole.TEACHER:
            profile, _ = TeacherProfile.objects.get_or_create(user=user)
            profile.is_active = False
            profile.save(update_fields=["is_active", "updated_at"])
            create_approval(request, "teacher_signup", "create", {"full_name": user.get_full_name()}, submitted_by=user)
            return api_response("Teacher signup sent for Prothoma super admin approval.", created=True, approval_required=True, user_id=user.pk)
        if user.role == UserRole.TEACHER and profile and not profile.is_active:
            return api_error("Teacher account is pending Prothoma super admin approval.", status.HTTP_403_FORBIDDEN)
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
