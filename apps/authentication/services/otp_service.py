from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from rest_framework import status

from apps.authentication.models import OTP, PasswordResetSession, UserRole
from apps.authentication.sms import send_otp_sms
from apps.authentication.utils.common import (
    _clear_otp_limits,
    _is_otp_locked,
    _register_otp_event,
    _resolve_contact,
    can_attempt_otp,
    generate_otp,
    get_tokens_for_user,
    get_valid_otp,
)
from apps.authentication.utils.emails import (
    forgot_password_email,
    send_verification_email,
)


def send_user_otp(
    user,
    *,
    purpose="verification",
    channel=None,
    destination=None,
    pending_contact="",
    code=None,
    enforce_rate_limit=False,
):
    """Create and deliver an OTP; callers keep control of their API responses."""
    if channel is None:
        channel = OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS

    if enforce_rate_limit and _is_otp_locked(user, "send"):
        return False, "Too many OTP send attempts. Please wait before trying again."

    if enforce_rate_limit and not _register_otp_event(user, "send"):
        return False, "Too many OTP send attempts. Please wait before trying again."

    code = code or generate_otp(
        user, channel=channel, pending_contact=pending_contact
    )

    try:
        import apps.authentication.views as auth_views
        send_email_fn = getattr(auth_views, "send_verification_email", send_verification_email)
        send_sms_fn = getattr(auth_views, "send_otp_sms", send_otp_sms)
    except (ImportError, AttributeError):
        send_email_fn = send_verification_email
        send_sms_fn = send_otp_sms

    if channel == OTP.CHANNEL_EMAIL:
        email_fn = forgot_password_email if purpose == "password_reset" else send_email_fn
        sent = email_fn(user, code, **({"recipient": destination} if destination else {}))
    else:
        sent = send_sms_fn(code, destination or user.phone_number)

    return bool(sent), None


def verify_user_otp(contact, code, otp_type="register", *, is_teacher=False, request=None):
    """
    Unified OTP verification handler for Student and Teacher registration/password reset.
    Returns: (success: bool, message: str, status_code: int, extra_data: dict)
    """
    if not contact or not code:
        msg = "Both contact and OTP code are required." if is_teacher else "Email/phone and OTP are required."
        return False, msg, status.HTTP_400_BAD_REQUEST, {}

    user = _resolve_contact(contact)
    if not user:
        return False, "User with this contact does not exist.", status.HTTP_404_NOT_FOUND, {}

    if _is_otp_locked(user, "verify") or _is_otp_locked(contact):
        msg = "Account is locked due to too many failed attempts. Try again in 30 minutes." if is_teacher else "Too many invalid OTP attempts. Please wait before trying again."
        return False, msg, status.HTTP_429_TOO_MANY_REQUESTS, {}

    otp_record = get_valid_otp(user, code)
    if otp_record is None:
        _register_otp_event(contact)
        if not _register_otp_event(user, "verify"):
            return False, "Too many invalid OTP attempts. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS, {}
        msg = "Invalid or expired OTP code." if is_teacher else "Invalid OTP."
        return False, msg, status.HTTP_400_BAD_REQUEST, {}

    is_pending_teacher_signup = is_teacher and user.role == UserRole.TEACHER
    user.is_verified = True
    user.is_active = not is_pending_teacher_signup
    user.save(update_fields=["is_verified", "is_active"])
    otp_record.is_used = True
    otp_record.save(update_fields=["is_used"])
    _clear_otp_limits(user, "verify", "send")
    _clear_otp_limits(contact, "verify", "send")

    normalized_type = (otp_type or "register").lower().strip()
    if normalized_type in ["forgot_password", "password_reset"]:
        session = PasswordResetSession.objects.create(
            user=user,
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        return True, "OTP verified successfully.", status.HTTP_200_OK, {"reset_token": str(session.token)}

    # Registration success flow
    if is_pending_teacher_signup:
        from apps.access_management.approval_views import create_approval
        create_approval(request, "teacher_signup", "create", {"full_name": user.get_full_name()}, submitted_by=user)
        return True, "Account verified. Teacher access is pending Prothoma super admin approval.", status.HTTP_200_OK, {"approval_required": True}

    tokens = get_tokens_for_user(user)
    msg = "Account verified successfully." if is_teacher else "OTP verified successfully."
    return True, msg, status.HTTP_200_OK, tokens


def resend_user_otp(contact, otp_type="register", *, is_teacher=False):
    """
    Unified OTP resend handler.
    Returns: (success: bool, message: str, status_code: int, extra_data: dict)
    """
    if not contact:
        msg = "Contact information is required." if is_teacher else "Email/phone is required."
        return False, msg, status.HTTP_400_BAD_REQUEST, {}

    normalized_type = (otp_type or "register").lower().strip()
    if normalized_type not in ["register", "forgot_password", "password_reset"]:
        return False, "Invalid OTP type.", status.HTTP_400_BAD_REQUEST, {}

    user = _resolve_contact(contact)
    if not user:
        return False, "User with this contact does not exist.", status.HTTP_404_NOT_FOUND, {}

    if user.is_verified and normalized_type == "register":
        return False, "User is already verified.", status.HTTP_400_BAD_REQUEST, {}

    if not can_attempt_otp(user, "send"):
        return False, "Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS, {}

    channel = OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS
    purpose = "password_reset" if normalized_type != "register" else "verification"
    sent, _ = send_user_otp(user, purpose=purpose, channel=channel)
    if not sent:
        return False, "Failed to send verification.", status.HTTP_500_INTERNAL_SERVER_ERROR, {}

    return True, "A new OTP has been sent to your contact.", status.HTTP_200_OK, {}
