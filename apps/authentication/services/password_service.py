from django.utils import timezone
from rest_framework import status

from apps.authentication.models import AuthProvider, OTP
from apps.authentication.services.otp_service import send_user_otp
from apps.authentication.utils.common import (
    _resolve_contact,
    can_attempt_otp,
    reset_password_with_token,
)
from apps.monitor.models import ActivityLog
from apps.monitor.utils import log_activity


def forgot_password_service(contact, *, is_teacher=False):
    """
    Handle forgot password requests for Student and Teacher.
    Returns: (success: bool, message: str, status_code: int, extra_data: dict)
    """
    if not contact:
        msg = "Email or phone number is required."
        return False, msg, status.HTTP_400_BAD_REQUEST, {}

    user = _resolve_contact(contact)
    if not user:
        return False, "User with this contact does not exist.", status.HTTP_404_NOT_FOUND, {}

    if not can_attempt_otp(user, "send"):
        return False, "Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS, {}

    channel = OTP.CHANNEL_EMAIL if user.email else OTP.CHANNEL_SMS
    sent, _ = send_user_otp(user, purpose="password_reset", channel=channel)
    if not sent:
        return False, "Failed to send password reset OTP.", status.HTTP_500_INTERNAL_SERVER_ERROR, {}

    return True, "A password reset OTP has been sent to your contact.", status.HTTP_200_OK, {}


def reset_password_service(contact, reset_token, new_password, confirm_password, *, is_teacher=False):
    """
    Handle password reset with token.
    Returns: (success: bool, message: str, status_code: int, extra_data: dict)
    """
    if not all([contact, reset_token, new_password, confirm_password]):
        return False, "All fields are required.", status.HTTP_400_BAD_REQUEST, {}

    if new_password != confirm_password:
        return False, "New passwords do not match.", status.HTTP_400_BAD_REQUEST, {}

    user = _resolve_contact(contact)
    if not user:
        return False, "User with this contact does not exist.", status.HTTP_404_NOT_FOUND, {}

    if not reset_password_with_token(user, reset_token, new_password):
        return False, "Invalid reset token.", status.HTTP_400_BAD_REQUEST, {}

    return True, "Password reset successfully.", status.HTTP_200_OK, {}


def change_password_service(user, current_password, new_password, confirm_password, *, otp=None, request=None, is_teacher=False):
    """
    Handle password change for authenticated users.
    Returns: (success: bool, message: str, status_code: int, extra_data: dict)
    """
    if not new_password or not confirm_password:
        msg = "Both new_password and confirm_password are required." if is_teacher else "New password and confirm password are required."
        return False, msg, status.HTTP_400_BAD_REQUEST, {}

    if new_password != confirm_password:
        return False, "New passwords do not match.", status.HTTP_400_BAD_REQUEST, {}

    if is_teacher and len(new_password) < 8:
        return False, "New password must be at least 8 characters long.", status.HTTP_400_BAD_REQUEST, {}

    is_google = user.auth_provider == AuthProvider.GOOGLE or not user.has_usable_password()

    if not is_google:
        if not current_password:
            return False, "Current password is required.", status.HTTP_400_BAD_REQUEST, {}
        if not user.check_password(current_password):
            return False, "Current password is incorrect.", status.HTTP_400_BAD_REQUEST, {}
    else:
        # For non-usable password accounts (Google OAuth)
        if is_teacher and otp:
            otp_record = OTP.objects.filter(
                user=user,
                code=otp,
                channel__in=[OTP.CHANNEL_EMAIL, OTP.CHANNEL_SMS],
                is_used=False,
                expires_at__gt=timezone.now(),
            ).first()
            if not otp_record:
                return False, "Invalid or expired OTP.", status.HTTP_400_BAD_REQUEST, {}
            otp_record.is_used = True
            otp_record.save(update_fields=["is_used"])

    user.set_password(new_password)
    if is_google:
        user.auth_provider = AuthProvider.LOCAL
    user.save()

    if is_teacher:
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
        return True, "Password updated successfully.", status.HTTP_200_OK, {}

    return True, "Password changed successfully.", status.HTTP_200_OK, {}
