from django.db.models import Count
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.approval_views import approval_payload, create_approval
from apps.access_management.common import _paginate
from apps.authentication.google import authenticate_google_user
from apps.authentication.models import OTP, UserRole
from apps.authentication.serializers import (
    StaffProfileSerializer,
    TeacherCourseSerializer,
    TeacherDirectoryListSerializer,
    TeacherLoginSerializer,
    TeacherProfileSerializer,
    TeacherRegisterSerializer,
)
from apps.authentication.services import (
    change_password_service,
    forgot_password_service,
    handle_logout,
    resend_user_otp,
    reset_password_service,
    send_contact_otp_service,
    send_user_otp,
    verify_contact_otp_service,
    verify_user_otp,
)
from apps.authentication.utils.common import (
    api_error,
    api_response,
    get_tokens_for_user,
)
from apps.courses.models import Course
from apps.monitor.models import ActivityLog
from apps.monitor.utils import log_activity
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
        code = request.data.get("code") or request.data.get("otp")
        otp_type = request.data.get("type") or request.data.get("otp_type") or "register"

        ok, msg, err_code, extra = verify_user_otp(contact, code, otp_type, is_teacher=True, request=request)
        if not ok:
            return api_error(msg, err_code)
        return api_response(msg, **extra)


class ResendOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone")
        otp_type = request.data.get("type") or request.data.get("otp_type") or "register"

        ok, msg, err_code, _ = resend_user_otp(contact, otp_type, is_teacher=True)
        if not ok:
            return api_error(msg, err_code)
        return api_response(msg)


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
        profiles = TeacherProfile.objects.filter(is_active=True, user__is_verified=True, is_published=True).select_related("user").order_by("full_name", "id")
        if pk is not None:
            profile = profiles.filter(pk=pk).first()
            if not profile:
                return api_error("Teacher profile not found.", status.HTTP_404_NOT_FOUND)
            data = TeacherProfileSerializer(profile, context={"request": request}).data
            courses = Course.objects.filter(
                teachers=profile, is_published=True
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
                allowed_fields = {
                    "full_name", "address", "bio", "quote", "profile_picture",
                    "teacher_qualification", "teacher_institution", "teacher_subject",
                    "teacher_experience_years", "institution_name", "education",
                    "experience_years", "teaching_subject",
                }
                try:
                    payload = approval_payload(
                        request.data,
                        allowed_keys=allowed_fields,
                        key_aliases={"avatar": "profile_picture", "profile_picture_file": "profile_picture"},
                    )
                except ValueError as exc:
                    return api_error(str(exc), status.HTTP_400_BAD_REQUEST)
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
    """Unified Change Password view for Teacher, Manager, Admin, Super Admin."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        current_password = request.data.get("current_password") or request.data.get("old_password")
        new_password = request.data.get("new_password")
        confirm_password = request.data.get("confirm_password") or request.data.get("confirm_new_password")
        otp = (request.data.get("otp") or request.data.get("current_email_otp") or request.data.get("current_otp") or "").strip()

        ok, msg, code, _ = change_password_service(
            request.user, current_password, new_password, confirm_password,
            otp=otp, request=request, is_teacher=True
        )
        if not ok:
            return api_error(msg, code)
        return api_response(msg)


class SettingsContactOTPView(APIView):
    """Unified Contact OTP view to add or verify email and phone numbers."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        action = (request.data.get("action") or "send").lower().strip()
        field = request.data.get("field")

        if action == "send":
            value = request.data.get("value")
            ok, msg, code, extra = send_contact_otp_service(request.user, field, value, allow_existing_overwrite=True)
            if not ok:
                return api_error(msg, code)
            channel_label = "email" if extra.get("channel") == OTP.CHANNEL_EMAIL else "mobile phone"
            target = extra.get("target", "")
            return api_response(f"A verification OTP has been sent to your {channel_label} ({target}).", data=extra)

        elif action == "verify":
            code = request.data.get("code") or request.data.get("otp")
            ok, msg, code_status, extra = verify_contact_otp_service(request.user, field, code, request=request, is_teacher=True)
            if not ok:
                return api_error(msg, code_status)
            return api_response(msg, data=extra)

        return api_error("Invalid action. Allowed: 'send' or 'verify'.", status.HTTP_400_BAD_REQUEST)


class ForgotPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone")
        ok, msg, code, _ = forgot_password_service(contact, is_teacher=True)
        if not ok:
            return api_error(msg, code)
        return api_response(msg)


class ResetPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone")
        reset_token = request.data.get("reset_token")
        new_password = request.data.get("password")
        confirm_password = request.data.get("confirm_password")

        ok, msg, code, _ = reset_password_service(contact, reset_token, new_password, confirm_password, is_teacher=True)
        if not ok:
            return api_error(msg, code)
        return api_response(msg)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        handle_logout(request.user, request.data.get("refresh_token"), is_student=False)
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
