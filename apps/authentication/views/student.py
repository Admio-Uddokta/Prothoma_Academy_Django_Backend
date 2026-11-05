from datetime import timedelta

from django.db import IntegrityError
from django.db.models import Count, Sum, IntegerField
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.views import APIView

from apps.authentication.models import AuthProvider, UserRole, OTP, PasswordResetSession, User
from apps.authentication.google import authenticate_google_user
from apps.authentication.serializers import (
    StudentLoginSerializer,
    StudentProfileSerializer,
    StudentRegisterSerializer,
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
    msg_response,
)
from apps.authentication.utils.student import _student_issue_session_login
from apps.authentication.utils.teacher import (
    _send_otp_for_user,
    forgot_password_email,
)
from apps.student_dashboard.models import PointTransaction, StudentDeviceSession, StudentProfile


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
        sent = send_verification_email(user, code) if user.email else auth_views.send_otp_sms(code, user.phone_number)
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
        user, created, error_msg, err_status = authenticate_google_user(
            request.data, expected_role=UserRole.STUDENT
        )
        if error_msg:
            return msg_response(error_msg, err_status)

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
        sent = forgot_password_email(user, code) if user.email else auth_views.send_otp_sms(code, user.phone_number)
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
        sent = send_verification_email(user, code, recipient=value) if channel == OTP.CHANNEL_EMAIL else auth_views.send_otp_sms(code, value)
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
