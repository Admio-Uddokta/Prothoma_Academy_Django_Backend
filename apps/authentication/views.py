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

from apps.authentication.models import OTP, PasswordResetSession, User
from apps.authentication.models import AuthProvider, UserRole
from apps.authentication.google import (
    GoogleOAuthConfigurationError,
    verify_google_id_token,
)
from apps.authentication.serializers import (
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
    generate_otp,
)
from apps.authentication.utils.student import _student_issue_session_login
from apps.authentication.utils.teacher import (
    _apply_google_profile,
    _send_otp_for_user,
    forgot_password_email,
    send_verification_email,
    send_security_otp_email,
)
from apps.student_dashboard.models import StudentDeviceSession, StudentProfile
from apps.teacher_dashboard.models import TeacherProfile


class RegisterView(APIView):
    def post(self, request):
        serializer = TeacherRegisterSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            channel = OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS
            channel_label = "email" if channel == OTP.CHANNEL_EMAIL else "phone number"
            code = generate_otp(user, channel=channel)
            sent, error_message = _send_otp_for_user(
                user,
                code,
                channel,
                user.phone_number if channel == OTP.CHANNEL_SMS else None,
            )
            if not sent:
                user.delete()
                return Response(
                    {"message": error_message or f"Failed to send OTP to your {channel_label}."},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
            return Response({"message": f"OTP sent to your {channel_label}. Please verify to complete registration."}, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class VerifyOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp = request.data.get("otp")
        otp_type = request.data.get("otp_type", "register")
        if not contact or not otp:
            return Response({"message": "Email/phone and OTP are required."}, status=status.HTTP_400_BAD_REQUEST)
        user = _resolve_contact(contact)
        if not user:
            return Response({"message": "User with this contact does not exist."}, status=status.HTTP_404_NOT_FOUND)
        if _is_otp_locked(user, "verify"):
            return Response({"message": "Too many invalid OTP attempts. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        try:
            otp_record = OTP.objects.get(user=user, code=otp, is_used=False, expires_at__gt=timezone.now())
        except OTP.DoesNotExist:
            if not _register_otp_event(user, "verify"):
                return Response({"message": "Too many invalid OTP attempts. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
            return Response({"message": "Invalid OTP."}, status=status.HTTP_400_BAD_REQUEST)
        user.is_verified = True
        user.is_active = True
        user.save(update_fields=["is_verified", "is_active"])
        otp_record.is_used = True
        otp_record.save(update_fields=["is_used"])
        _clear_otp_limits(user, "verify", "send")
        response_data = {"message": "OTP verified successfully."}
        if otp_type != "register":
            session = PasswordResetSession.objects.create(user=user, expires_at=timezone.now() + timedelta(minutes=15))
            response_data["reset_token"] = str(session.token)
        else:
            refresh = RefreshToken.for_user(user)
            access = refresh.access_token
            response_data["refresh_token"] = str(refresh)
            response_data["access_token"] = str(access)
            response_data["access_token_expires_at"] = timezone.now() + access.lifetime
            response_data["expires_in"] = int(access.lifetime.total_seconds())
        return Response(response_data)


class ResendOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp_type = request.data.get("otp_type", "register")
        if not contact:
            return Response({"message": "Email/phone is required."}, status=status.HTTP_400_BAD_REQUEST)
        
        user = _resolve_contact(contact)
        if not user:
            return Response({"message": "User with this contact does not exist."}, status=status.HTTP_404_NOT_FOUND)
        if user.is_verified and otp_type == "register":
            return Response({"message": "User is already verified."}, status=status.HTTP_400_BAD_REQUEST)
        if _is_otp_locked(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        if not _register_otp_event(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        
        code = generate_otp(user, channel=OTP.CHANNEL_SMS if user.phone_number and not user.email else OTP.CHANNEL_EMAIL)
        sent = send_verification_email(user, code) if user.email else send_otp_sms(code, user.phone_number)
        if not sent:
            return Response({"message": "Failed to send verification."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"message": "A new OTP has been sent to your contact."})


class LoginView(APIView):
    def post(self, request):
        serializer = TeacherLoginSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.validated_data["user"]
            try:
                TeacherProfile.objects.update_or_create(user=user)
            except IntegrityError:
                pass
            refresh = RefreshToken.for_user(user)
            access = refresh.access_token
            return Response({
                "message": "Teacher login successful",
                "refresh_token": str(refresh),
                "access_token": str(access),
                "access_token_expires_at": timezone.now() + access.lifetime,
                "expires_in": int(access.lifetime.total_seconds()),
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "name": user.get_full_name(),
                    "profile_picture": user.profile.profile_picture.url if hasattr(user, "profile") and hasattr(user.profile, "profile_picture") and user.profile.profile_picture else None,
                },
            })
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class TeacherSecurityOTPView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        profile = getattr(user, "teacher_profile", None)
        if not profile:
            return Response({"message": "Teacher profile not found."}, status=status.HTTP_404_NOT_FOUND)

        if not user.email:
            return Response({"message": "No email address found for this teacher account."}, status=status.HTTP_400_BAD_REQUEST)

        if _is_otp_locked(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        if not _register_otp_event(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        code = generate_otp(user, channel=OTP.CHANNEL_EMAIL)
        sent = send_security_otp_email(user, code, recipient=user.email)

        if not sent:
            return Response({"message": "Could not send security OTP. Please try again later."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response({
            "message": f"A security verification OTP has been sent to your current email ({user.email}).",
            "email": user.email,
        }, status=status.HTTP_200_OK)


class TeacherProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = getattr(request.user, "teacher_profile", None)
        if not profile:
            return Response({"message": "Teacher profile not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response({
            "message": "Teacher profile retrieved successfully",
            "data": TeacherProfileSerializer(profile, context={"request": request}).data,
        })

    def put(self, request):
        profile = getattr(request.user, "teacher_profile", None)
        if not profile:
            return Response({"message": "Teacher profile not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = TeacherProfileSerializer(profile, data=request.data, partial=True, context={"request": request})
        if serializer.is_valid():
            serializer.save()
            return Response({"message": "Teacher profile updated successfully", "data": serializer.data})
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class TeacherDirectoryView(APIView):
    """Public teacher directory: list profiles or retrieve one profile by ID."""

    def get(self, request, pk=None):
        profiles = TeacherProfile.objects.select_related("user").order_by("full_name", "id")
        if pk is not None:
            profile = profiles.filter(pk=pk).first()
            if not profile:
                return Response(
                    {"message": "Teacher profile not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            data = TeacherProfileSerializer(
                profile,
                context={"request": request},
            ).data
            courses = profile.teacher_courses.filter(is_published=True).select_related(
                "subcategory__category"
            ).annotate(
                modules_count=Count("modules", distinct=True),
                cq_count=Count("modules__cqs", distinct=True),
                mcq_count=Count("modules__course_mcqs", distinct=True),
            )
            data["courses"] = TeacherCourseSerializer(
                courses,
                many=True,
                context={"request": request},
            ).data
            return Response(
                {
                    "message": "Teacher profile retrieved successfully",
                    "data": data,
                },
                status=status.HTTP_200_OK,
            )

        serializer = TeacherDirectoryListSerializer(
            profiles,
            many=True,
            context={"request": request},
        )
        return Response(
            {
                "message": "Teacher profiles retrieved successfully",
                "data": serializer.data,
                "count": len(serializer.data),
            },
            status=status.HTTP_200_OK,
        )


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        new_password = request.data.get("new_password")
        confirm_password = request.data.get("confirm_password")

        if not new_password or not confirm_password:
            return Response({"message": "New password and confirm password are required."}, status=status.HTTP_400_BAD_REQUEST)
        if new_password != confirm_password:
            return Response({"message": "New passwords do not match."}, status=status.HTTP_400_BAD_REQUEST)

        if user.has_usable_password():
            current_password = request.data.get("current_password")
            if not current_password:
                return Response({"message": "Current password is required."}, status=status.HTTP_400_BAD_REQUEST)
            if not user.check_password(current_password):
                return Response({"message": "Current password is incorrect."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            otp = (request.data.get("otp") or request.data.get("current_email_otp") or "").strip()
            if not otp:
                return Response({
                    "message": "You logged in with Google and do not have a password set. An OTP sent to your current email is required to set a password. Please request a security OTP first."
                }, status=status.HTTP_400_BAD_REQUEST)
            otp_record = OTP.objects.filter(
                user=user,
                code=otp,
                channel=OTP.CHANNEL_EMAIL,
                is_used=False,
                expires_at__gt=timezone.now(),
            ).first()
            if not otp_record:
                return Response({"message": "Invalid or expired OTP."}, status=status.HTTP_400_BAD_REQUEST)
            otp_record.is_used = True
            otp_record.save(update_fields=["is_used"])

        user.set_password(new_password)
        user.save()
        return Response({"message": "Password updated successfully."})


class ForgotPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone")
        user = _resolve_contact(contact)
        if not user:
            return Response({"message": "User with this contact does not exist."}, status=status.HTTP_404_NOT_FOUND)
        if _is_otp_locked(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        code = generate_otp(user, channel=OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS)
        sent = forgot_password_email(user, code) if user.email else send_otp_sms(code, user.phone_number)
        if not _register_otp_event(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        if not sent:
            return Response({"message": "Failed to send password reset OTP."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"message": "A password reset OTP has been sent to your contact."})


class ResetPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone")
        reset_token = request.data.get("reset_token")
        new_password = request.data.get("password")
        confirm_password = request.data.get("confirm_password")
        if not contact or not reset_token or not new_password or not confirm_password:
            return Response({"message": "All fields are required."}, status=status.HTTP_400_BAD_REQUEST)
        if new_password != confirm_password:
            return Response({"message": "New passwords do not match."}, status=status.HTTP_400_BAD_REQUEST)
        user = _resolve_contact(contact)
        if not user:
            return Response({"message": "User with this contact does not exist."}, status=status.HTTP_404_NOT_FOUND)
        try:
            session = PasswordResetSession.objects.get(user=user, token=reset_token, is_used=False, expires_at__gt=timezone.now())
        except PasswordResetSession.DoesNotExist:
            return Response({"message": "Invalid reset token."}, status=status.HTTP_400_BAD_REQUEST)
        user.set_password(new_password)
        user.save()
        session.is_used = True
        session.save(update_fields=["is_used"])
        return Response({"message": "Password reset successfully."})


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
        return Response({"message": "Logged out successfully."}, status=status.HTTP_200_OK)


class TeacherGoogleOAuthLoginView(APIView):
    def post(self, request):
        # Google Identity Services posts its ID token as ``credential``.
        # ``id_token`` is accepted as a compatibility alias for API clients.
        id_token = request.data.get("credential") or request.data.get("id_token")
        if not id_token:
            return Response(
                {"message": "Google credential is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            decoded_token = verify_google_id_token(id_token)
        except GoogleOAuthConfigurationError:
            return Response(
                {"message": "Google sign-in is not configured."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception:
            return Response(
                {"message": "Invalid Google credential."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = (decoded_token.get("email") or "").strip()
        google_id = (decoded_token.get("sub") or "").strip()
        if not email or not google_id:
            return Response(
                {"message": "Google account email or subject is missing."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if decoded_token.get("email_verified") is not True:
            return Response(
                {"message": "The Google account email is not verified."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        full_name = (request.data.get("full_name") or decoded_token.get("name") or "").strip()
        address = (request.data.get("address") or decoded_token.get("address") or "").strip()
        profile_picture_url = (request.data.get("profile_picture_url") or decoded_token.get("picture") or "").strip()

        normalized_email = email.lower()
        user = User.objects.filter(google_id=google_id).first()
        if user is None:
            user = User.objects.filter(email__iexact=normalized_email).first()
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
                return Response(
                    {"message": "This account is not registered as a teacher."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if user.google_id and user.google_id != google_id:
                return Response(
                    {"message": "This email is already linked to another Google account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not user.is_active:
                user.is_active = True
            if not user.is_verified:
                user.is_verified = True
            update_fields = ["is_active", "is_verified"]
            if full_name and user.full_name != full_name:
                user.full_name = full_name
                update_fields.append("full_name")
            if user.google_id != google_id:
                user.google_id = google_id
                update_fields.append("google_id")
            if user.auth_provider != AuthProvider.GOOGLE:
                user.auth_provider = AuthProvider.GOOGLE
                update_fields.append("auth_provider")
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

        refresh = RefreshToken.for_user(user)
        access = refresh.access_token

        profile = getattr(user, "teacher_profile", None) or getattr(user, "profile", None)
        picture = profile.profile_picture.url if profile and profile.profile_picture else None
        if picture and request is not None:
            picture = request.build_absolute_uri(picture)

        return Response({
            "message": "Google login successful",
            "refresh_token": str(refresh),
            "access_token": str(access),
            "access_token_expires_at": timezone.now() + access.lifetime,
            "expires_in": int(access.lifetime.total_seconds()),
            "user": {
                "id": user.id,
                "email": user.email,
                "name": user.get_full_name(),
                "role": user.role,
                "profile_picture": picture,
            },
            "created": created,
        })


class StudentRegisterView(APIView):
    def post(self, request):
        serializer = StudentRegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.save()

        channel = OTP.CHANNEL_SMS if user.phone_number and not user.email else OTP.CHANNEL_EMAIL
        code = generate_otp(user, channel=channel)
        sent, error_message = _send_otp_for_user(
            user,
            code,
            channel,
            user.phone_number if channel == OTP.CHANNEL_SMS else None,
        )

        if not sent:
            user.delete()
            return Response(
                {"message": error_message or "We could not send the OTP. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {"message": "OTP sent to your contact. Please verify to complete registration."},
            status=status.HTTP_201_CREATED,
        )


class StudentVerifyOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp = request.data.get("otp")
        otp_type = request.data.get("otp_type", "register")

        if not contact or not otp:
            return Response({"message": "Email/phone and OTP are required."}, status=status.HTTP_400_BAD_REQUEST)

        user = _resolve_contact(contact)
        if not user:
            return Response({"message": "User with this contact does not exist."}, status=status.HTTP_404_NOT_FOUND)
        if _is_otp_locked(user, "verify"):
            return Response({"message": "Too many invalid OTP attempts. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        try:
            otp_record = OTP.objects.get(user=user, code=otp, is_used=False, expires_at__gt=timezone.now())
        except OTP.DoesNotExist:
            if not _register_otp_event(user, "verify"):
                return Response({"message": "Too many invalid OTP attempts. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
            return Response({"message": "Invalid OTP."}, status=status.HTTP_400_BAD_REQUEST)

        user.is_verified = True
        user.is_active = True
        user.save(update_fields=["is_verified", "is_active"])

        otp_record.is_used = True
        otp_record.save(update_fields=["is_used"])
        _clear_otp_limits(user, "verify", "send")

        if otp_type != "register":
            session = PasswordResetSession.objects.create(user=user, expires_at=timezone.now() + timedelta(minutes=15))
            return Response({"message": "OTP verified successfully.", "reset_token": str(session.token)})

        refresh = RefreshToken.for_user(user)
        access = refresh.access_token
        return Response(
            {
                "message": "OTP verified successfully.",
                "refresh_token": str(refresh),
                "access_token": str(access),
                "access_token_expires_at": timezone.now() + access.lifetime,
                "expires_in": int(access.lifetime.total_seconds()),
            },
            status=status.HTTP_200_OK,
        )


class StudentResendOTPView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        otp_type = request.data.get("otp_type")

        if not contact:
            return Response({"message": "Email/phone is required."}, status=status.HTTP_400_BAD_REQUEST)
        if otp_type not in ["register", "forgot_password"]:
            return Response({"message": "Invalid OTP type."}, status=status.HTTP_400_BAD_REQUEST)
        user = _resolve_contact(contact)

        if not user:
            return Response({"message": "User with this contact does not exist."}, status=status.HTTP_404_NOT_FOUND)
        if user.is_verified and otp_type == "register":
            return Response({"message": "User is already verified."}, status=status.HTTP_400_BAD_REQUEST)
        if _is_otp_locked(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        if not _register_otp_event(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        code = generate_otp(user, channel=OTP.CHANNEL_SMS if user.phone_number and not user.email else OTP.CHANNEL_EMAIL)
        sent = send_verification_email(user, code) if user.email else send_otp_sms(code, user.phone_number)
        if not sent:
            return Response({"message": "Failed to send verification."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"message": "A new OTP has been sent to your contact."}, status=status.HTTP_200_OK)


class StudentLoginView(APIView):
    def post(self, request):
        serializer = StudentLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.validated_data["user"]
        return _student_issue_session_login(request, user)


class StudentGoogleOAuthLoginView(APIView):
    def post(self, request):
        # Google Identity Services posts its ID token as ``credential``.
        # ``id_token`` is accepted as a compatibility alias for API clients.
        id_token = request.data.get("credential") or request.data.get("id_token")
        if not id_token:
            return Response(
                {"message": "Google credential is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            decoded_token = verify_google_id_token(id_token)
        except GoogleOAuthConfigurationError:
            return Response(
                {"message": "Google sign-in is not configured."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception:
            return Response(
                {"message": "Invalid Google credential."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = (decoded_token.get("email") or "").strip()
        google_id = (decoded_token.get("sub") or "").strip()
        if not email or not google_id:
            return Response(
                {"message": "Google account email or subject is missing."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if decoded_token.get("email_verified") is not True:
            return Response(
                {"message": "The Google account email is not verified."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        full_name = (request.data.get("full_name") or decoded_token.get("name") or "").strip()
        profile_picture_url = (request.data.get("profile_picture_url") or decoded_token.get("picture") or "").strip()

        normalized_email = email.lower()
        user = User.objects.filter(google_id=google_id).first()
        if user is None:
            user = User.objects.filter(email__iexact=normalized_email).first()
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
                return Response({"message": "This account is not registered as a student."}, status=status.HTTP_400_BAD_REQUEST)
            if user.google_id and user.google_id != google_id:
                return Response(
                    {"message": "This email is already linked to another Google account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not user.is_active:
                user.is_active = True
            if not user.is_verified:
                user.is_verified = True
            update_fields = ["is_active", "is_verified"]
            if user.google_id != google_id:
                user.google_id = google_id
                update_fields.append("google_id")
            if user.auth_provider != AuthProvider.GOOGLE:
                user.auth_provider = AuthProvider.GOOGLE
                update_fields.append("auth_provider")
            user.save(update_fields=update_fields)

        try:
            profile, _ = StudentProfile.objects.update_or_create(
                user=user,
                defaults={
                    "full_name": full_name or user.full_name,
                    "phone_number": user.phone_number,
                },
            )
            _apply_google_profile(
                user,
                profile,
                full_name=full_name or user.full_name,
                profile_picture_url=profile_picture_url,
            )
        except IntegrityError:
            pass

        return _student_issue_session_login(request, user, created=created)


class StudentForgotPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        if not contact:
            return Response({"message": "Email or phone number is required."}, status=status.HTTP_400_BAD_REQUEST)

        user = _resolve_contact(contact)
        if not user:
            return Response({"message": "User with this contact does not exist."}, status=status.HTTP_404_NOT_FOUND)
        if _is_otp_locked(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        if not _register_otp_event(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        code = generate_otp(user, channel=OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS)
        sent = forgot_password_email(user, code) if user.email else send_otp_sms(code, user.phone_number)
        if not sent:
            return Response({"message": "Failed to send password reset OTP."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"message": "A password reset OTP has been sent to your contact."}, status=status.HTTP_200_OK)


class StudentResetPasswordView(APIView):
    def post(self, request):
        contact = request.data.get("email_or_phone") or request.data.get("email")
        reset_token = request.data.get("reset_token")
        new_password = request.data.get("password") or request.data.get("new_password")
        confirm_password = request.data.get("confirm_password")

        if not contact or not reset_token or not new_password or not confirm_password:
            return Response({"message": "All fields are required."}, status=status.HTTP_400_BAD_REQUEST)
        if new_password != confirm_password:
            return Response({"message": "New passwords do not match."}, status=status.HTTP_400_BAD_REQUEST)

        user = _resolve_contact(contact)
        if not user:
            return Response({"message": "User with this contact does not exist."}, status=status.HTTP_404_NOT_FOUND)

        try:
            session = PasswordResetSession.objects.get(user=user, token=reset_token, is_used=False, expires_at__gt=timezone.now())
        except PasswordResetSession.DoesNotExist:
            return Response({"message": "Invalid reset token."}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.save()
        session.is_used = True
        session.save(update_fields=["is_used"])
        return Response({"message": "Password reset successfully."}, status=status.HTTP_200_OK)


class StudentChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        is_google_login = user.auth_provider == 'google' or not user.has_usable_password()
        return Response({"is_google_login": is_google_login}, status=status.HTTP_200_OK)

    def post(self, request):
        user = request.user
        is_google_login = user.auth_provider == 'google' or not user.has_usable_password()
        
        current_password = request.data.get("current_password")
        new_password = request.data.get("new_password")
        confirm_password = request.data.get("confirm_password")

        if not new_password or not confirm_password:
            return Response({"message": "New password and confirm password are required."}, status=status.HTTP_400_BAD_REQUEST)
        
        if not is_google_login and not current_password:
            return Response({"message": "Current password is required."}, status=status.HTTP_400_BAD_REQUEST)

        if new_password != confirm_password:
            return Response({"message": "New passwords do not match."}, status=status.HTTP_400_BAD_REQUEST)
            
        if not is_google_login and not user.check_password(current_password):
            return Response({"message": "Current password is incorrect."}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        if is_google_login:
            user.auth_provider = AuthProvider.LOCAL
        user.save()
        return Response({"message": "Password changed successfully."}, status=status.HTTP_200_OK)


class StudentLogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            refresh_token = request.data.get("refresh_token")
            if refresh_token:
                token = RefreshToken(refresh_token)
                token.blacklist()
                StudentDeviceSession.objects.filter(user=request.user, jti=token.get("jti")).delete()
        except Exception:
            pass
        return Response({"message": "Logout successful"}, status=status.HTTP_205_RESET_CONTENT)


class StudentActiveSessionView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        active = StudentDeviceSession.objects.filter(user=request.user, expires_at__gt=timezone.now()).order_by("-created_at").first()
        if not active:
            return Response({"data": None}, status=status.HTTP_200_OK)
        return Response({"data": {"device": "Unknown device", "user_agent": active.user_agent, "ip_address": active.ip_address, "last_seen": active.last_seen, "created_at": active.created_at}}, status=status.HTTP_200_OK)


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
            return Response({"message": "Student profile not found."}, status=status.HTTP_404_NOT_FOUND)
        
        
        
        point = PointTransaction.objects.filter(user=request.user).aggregate(
            total=Coalesce(Sum("points"), 0, output_field=IntegerField())
        )["total"]

        serializer = StudentProfileSerializer(profile, context={"request": request})
        data = serializer.data
        data["point"] = point

        return Response({"message": "Student profile retrieved successfully", "data": data}, status=status.HTTP_200_OK)

    def put(self, request):
        profile = self._get_profile(request.user)
        if not profile:
            return Response({"message": "Student profile not found."}, status=status.HTTP_404_NOT_FOUND)
        requested_email = request.data.get("email")
        requested_phone = request.data.get("phone_number")
        if requested_email is not None and requested_email.strip().lower() != (request.user.email or "").lower():
            return Response(
                {"message": "Email cannot be changed here. Add a missing email through contact OTP verification."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if requested_phone is not None:
            normalized_phone = requested_phone.replace(" ", "").replace("-", "")
            if normalized_phone != (request.user.phone_number or ""):
                return Response(
                    {"message": "Phone number cannot be changed here. Add a missing phone number through contact OTP verification."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        serializer = StudentProfileSerializer(profile, data=request.data, partial=True, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response({"message": "Student profile updated successfully", "data": serializer.data}, status=status.HTTP_200_OK)


class StudentContactOTPView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        action = (request.data.get("action") or "send").lower()
        if action == "verify":
            return self._verify(request)
        return self._send(request)

    def _send(self, request):
        field = request.data.get("field")
        value = (request.data.get("value") or "").strip()
        if field not in ("email", "phone_number"):
            return Response({"message": "Invalid field. Use 'email' or 'phone_number'."}, status=status.HTTP_400_BAD_REQUEST)
        if not value:
            return Response({"message": "A value is required."}, status=status.HTTP_400_BAD_REQUEST)

        user = request.user
        current = (getattr(user, field) or "").strip()
        if current:
            return Response({"message": f"Your {field} is already set and cannot be changed."}, status=status.HTTP_400_BAD_REQUEST)

        if _is_otp_locked(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        if not _register_otp_event(user, "send"):
            return Response({"message": "Too many OTP requests. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        if field == "email":
            value = User.objects.normalize_email(value)
            if User.objects.filter(email=value).exclude(pk=user.pk).exists():
                return Response({"message": "This email is already in use."}, status=status.HTTP_400_BAD_REQUEST)
            channel = OTP.CHANNEL_EMAIL
            user.email = value
        else:
            normalized = value.replace(" ", "").replace("-", "")
            if not (normalized.startswith("+") or normalized.isdigit()) or not (10 <= len(normalized) <= 15):
                return Response({"message": "Enter a valid phone number."}, status=status.HTTP_400_BAD_REQUEST)
            if User.objects.filter(phone_number=normalized).exclude(pk=user.pk).exists():
                return Response({"message": "This phone number is already in use."}, status=status.HTTP_400_BAD_REQUEST)
            value = normalized
            channel = OTP.CHANNEL_SMS

        code = generate_otp(user, channel=channel, pending_contact=value)
        if channel == OTP.CHANNEL_EMAIL:
            sent = send_verification_email(user, code, recipient=value)
        else:
            sent = send_otp_sms(code, value)

        if not sent:
            return Response({"message": "Could not send the OTP. Please try again later."}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"message": f"OTP sent to your {field}. Verify to confirm."}, status=status.HTTP_200_OK)

    def _verify(self, request):
        field = request.data.get("field")
        otp = request.data.get("otp")
        if field not in ("email", "phone_number"):
            return Response({"message": "Invalid field. Use 'email' or 'phone_number'."}, status=status.HTTP_400_BAD_REQUEST)
        if not otp:
            return Response({"message": "OTP is required."}, status=status.HTTP_400_BAD_REQUEST)

        user = request.user
        if _is_otp_locked(user, "verify"):
            return Response({"message": "Too many invalid OTP attempts. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)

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
                return Response({"message": "Too many invalid OTP attempts. Please wait before trying again."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
            return Response({"message": "Invalid or expired OTP."}, status=status.HTTP_400_BAD_REQUEST)

        otp_record.is_used = True
        otp_record.save(update_fields=["is_used"])
        if field == "email":
            user.email = otp_record.pending_contact
            user.save(update_fields=["email"])
        else:
            user.phone_number = otp_record.pending_contact
            user.save(update_fields=["phone_number"])
            StudentProfile.objects.filter(user=user).update(
                phone_number=otp_record.pending_contact
            )
        user.is_verified = True
        user.save(update_fields=["is_verified"])
        _clear_otp_limits(user, "send", "verify")

        return Response({"message": f"Your {field} has been verified successfully.", "email": user.email, "phone_number": user.phone_number}, status=status.HTTP_200_OK)
