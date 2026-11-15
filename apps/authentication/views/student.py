from django.db import IntegrityError
from django.db.models import IntegerField, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.google import authenticate_google_user
from apps.authentication.models import AuthProvider, OTP, UserRole
from apps.authentication.serializers import (
    StudentLoginSerializer,
    StudentProfileSerializer,
    StudentRegisterSerializer,
)
from apps.authentication.services import (
    change_password_service,
    forgot_password_service,
    handle_logout,
    issue_student_session,
    resend_user_otp,
    reset_password_service,
    send_contact_otp_service,
    send_user_otp,
    verify_contact_otp_service,
    verify_user_otp,
)
from apps.authentication.utils.common import msg_response
from apps.student_dashboard.models import PointTransaction, StudentDeviceSession, StudentProfile


class StudentRegisterView(APIView):
    def post(self, request):
        serializer = StudentRegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.save()
        channel = OTP.CHANNEL_SMS if user.phone_number and not user.email else OTP.CHANNEL_EMAIL
        sent, error_message = send_user_otp(
            user,
            channel=channel,
            destination=user.phone_number if channel == OTP.CHANNEL_SMS else None,
            enforce_rate_limit=True,
        )
        if not sent:
            user.delete()
            return msg_response(error_message or "We could not send the OTP. Please try again.", status.HTTP_500_INTERNAL_SERVER_ERROR)

        return msg_response("OTP sent to your contact. Please verify to complete registration.", status.HTTP_201_CREATED)


class StudentVerifyOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp = request.data.get("otp") or request.data.get("code")
        otp_type = request.data.get("otp_type", "register")

        ok, msg, code, extra = verify_user_otp(contact, otp, otp_type, is_teacher=False)
        return msg_response(msg, code, **extra)


class StudentResendOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp_type = request.data.get("otp_type")

        ok, msg, code, _ = resend_user_otp(contact, otp_type, is_teacher=False)
        return msg_response(msg, code)


class StudentLoginView(APIView):
    def post(self, request):
        serializer = StudentLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        return issue_student_session(request, serializer.validated_data["user"])


class StudentGoogleOAuthLoginView(APIView):
    def post(self, request):
        user, created, error_msg, err_status = authenticate_google_user(
            request.data, expected_role=UserRole.STUDENT
        )
        if error_msg:
            return msg_response(error_msg, err_status)
        return issue_student_session(request, user, created=created)


class StudentForgotPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        ok, msg, code, _ = forgot_password_service(contact, is_teacher=False)
        return msg_response(msg, code)


class StudentResetPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        reset_token = request.data.get("reset_token")
        new_password = request.data.get("password") or request.data.get("new_password")
        confirm_password = request.data.get("confirm_password")

        ok, msg, code, _ = reset_password_service(contact, reset_token, new_password, confirm_password, is_teacher=False)
        return msg_response(msg, code)


class StudentChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        return Response({"is_google_login": user.auth_provider == AuthProvider.GOOGLE or not user.has_usable_password()}, status=status.HTTP_200_OK)

    def post(self, request):
        current_pwd = request.data.get("current_password")
        new_pwd = request.data.get("new_password")
        confirm_pwd = request.data.get("confirm_password")

        ok, msg, code, _ = change_password_service(request.user, current_pwd, new_pwd, confirm_pwd, is_teacher=False)
        return msg_response(msg, code)


class StudentLogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        handle_logout(request.user, request.data.get("refresh_token"), is_student=True)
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
        field = request.data.get("field")

        if action == "verify":
            otp = request.data.get("otp") or request.data.get("code")
            ok, msg, code, extra = verify_contact_otp_service(request.user, field, otp, request=request, is_teacher=False)
            return msg_response(msg, code, **extra)
        else:
            value = request.data.get("value")
            ok, msg, code, _ = send_contact_otp_service(request.user, field, value, allow_existing_overwrite=False)
            return msg_response(msg, code)
