from django.db import IntegrityError
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authentication.models import OTP, PasswordResetSession, UserRole
from apps.authentication.utils.common import (
    _clear_otp_limits,
    _is_otp_locked,
    _register_otp_event,
    _resolve_contact,
)
from apps.student_dashboard.models import StudentDeviceSession, StudentProfile
from apps.authentication.utils.teacher import forgot_password_email, send_verification_email
from apps.student_dashboard.services.learning import award_daily_login_points


def _student_issue_session_login(request, user, created=False):
    force = bool(request.data.get("force"))

    active = (
        StudentDeviceSession.objects.filter(
            user=user, expires_at__gt=timezone.now()
        )
        .order_by("-created_at")
        .first()
    )
    if active and not force:
        return Response(
            {
                "message": "You are already logged in on another device.",
                "has_active_session": True,
                "device": "Unknown device",
                "last_seen": active.last_seen,
            },
            status=status.HTTP_409_CONFLICT,
        )

    if force:
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

        for session in StudentDeviceSession.objects.filter(user=user):
            try:
                outstanding = OutstandingToken.objects.filter(token=session.jti).first()
                if outstanding:
                    BlacklistedToken.objects.get_or_create(token=outstanding)
            except Exception:
                pass
            session.delete()

    refresh = RefreshToken.for_user(user)
    StudentDeviceSession.objects.create(
        user=user,
        jti=refresh.get("jti"),
        user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:255],
        ip_address=request.META.get("REMOTE_ADDR") or None,
        expires_at=timezone.now() + refresh.lifetime,
    )
    login_rewards = award_daily_login_points(user)

    profile = getattr(user, "student_profile", None)
    picture = profile.profile_picture.url if profile and profile.profile_picture else None
    if picture and request is not None:
        picture = request.build_absolute_uri(picture)

    return Response(
        {
            "message": "Student login successful",
            "refresh_token": str(refresh),
            "access_token": str(refresh.access_token),
            "access_token_expires_at": timezone.now() + refresh.access_token.lifetime,
            "expires_in": int(refresh.access_token.lifetime.total_seconds()),
            "user": {
                "id": user.id,
                "email": user.email,
                "name": user.get_full_name(),
                "profile_picture": picture,
            },
            "created": created,
            "login_rewards": login_rewards,
        },
        status=status.HTTP_200_OK,
    )
