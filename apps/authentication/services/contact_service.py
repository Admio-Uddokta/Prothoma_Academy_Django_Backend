from rest_framework import status

from apps.access_management.models import ManagerProfile
from apps.authentication.models import OTP, User
from apps.authentication.services.otp_service import send_user_otp
from apps.authentication.utils.common import (
    _clear_otp_limits,
    _is_otp_locked,
    _register_otp_event,
    can_attempt_otp,
    get_valid_otp,
)
from apps.monitor.models import ActivityLog
from apps.monitor.utils import log_activity
from apps.student_dashboard.models import StudentProfile
from apps.teacher_dashboard.models import TeacherProfile


def send_contact_otp_service(user, field, value="", *, allow_existing_overwrite=True):
    """
    Handle sending OTP for email or phone verification/change.
    Returns: (success: bool, message: str, status_code: int, extra_data: dict)
    """
    if field not in ("email", "phone_number"):
        return False, "Invalid field. Use 'email' or 'phone_number'.", status.HTTP_400_BAD_REQUEST, {}

    value = (value or "").strip()
    if not value:
        if allow_existing_overwrite:
            value = getattr(user, field, None) or ""
        if not value:
            return False, f"{field.replace('_', ' ').capitalize()} is required.", status.HTTP_400_BAD_REQUEST, {}

    if not allow_existing_overwrite and (getattr(user, field) or "").strip():
        return False, f"Your {field} is already set and cannot be changed.", status.HTTP_400_BAD_REQUEST, {}

    if not can_attempt_otp(user, "send"):
        return False, "Too many OTP requests. Please wait before trying again.", status.HTTP_429_TOO_MANY_REQUESTS, {}

    if field == "email":
        value = User.objects.normalize_email(value)
        if User.objects.filter(email=value).exclude(pk=user.pk).exists():
            return False, "This email is already in use.", status.HTTP_400_BAD_REQUEST, {}
        channel = OTP.CHANNEL_EMAIL
    else:
        normalized = value.replace(" ", "").replace("-", "")
        if not (normalized.startswith("+") or normalized.isdigit()) or not (10 <= len(normalized) <= 15):
            return False, "Enter a valid phone number.", status.HTTP_400_BAD_REQUEST, {}
        if User.objects.filter(phone_number=normalized).exclude(pk=user.pk).exists():
            return False, "This phone number is already in use.", status.HTTP_400_BAD_REQUEST, {}
        value = normalized
        channel = OTP.CHANNEL_SMS

    sent, _ = send_user_otp(
        user,
        channel=channel,
        destination=value,
        pending_contact=value,
    )
    if not sent:
        return False, f"Could not send OTP. Please try again later.", status.HTTP_400_BAD_REQUEST, {}

    channel_label = "email" if channel == OTP.CHANNEL_EMAIL else "mobile phone"
    return True, f"OTP sent to your {field}. Verify to confirm.", status.HTTP_200_OK, {
        "field": field,
        "target": value,
        "channel": channel,
    }


def verify_contact_otp_service(user, field, code, *, request=None, is_teacher=False):
    """
    Handle verifying OTP and updating contact (email/phone).
    Returns: (success: bool, message: str, status_code: int, extra_data: dict)
    """
    if field not in ("email", "phone_number"):
        return False, "Invalid field. Use 'email' or 'phone_number'.", status.HTTP_400_BAD_REQUEST, {}

    code = (code or "").strip()
    if not code:
        return False, "OTP is required." if not is_teacher else "Verification code is required.", status.HTTP_400_BAD_REQUEST, {}

    contact_key = user.email or user.phone_number or str(user.pk)
    if _is_otp_locked(user, "verify") or _is_otp_locked(contact_key):
        return False, "Too many failed attempts. Try again later.", status.HTTP_429_TOO_MANY_REQUESTS, {}

    if not can_attempt_otp(user, "verify"):
        return False, "Too many failed attempts. Please wait 15 minutes before trying again.", status.HTTP_429_TOO_MANY_REQUESTS, {}

    channel = OTP.CHANNEL_EMAIL if field == "email" else OTP.CHANNEL_SMS
    otp = get_valid_otp(user, code, channel=channel)

    if not otp:
        _register_otp_event(user, "verify")
        _register_otp_event(contact_key)
        return False, "Invalid or expired OTP." if not is_teacher else "Invalid or expired OTP code.", status.HTTP_400_BAD_REQUEST, {}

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
    _clear_otp_limits(contact_key, "send", "verify")

    if is_teacher:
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
        return True, f"Your {field.replace('_', ' ')} has been verified and updated successfully.", status.HTTP_200_OK, {
            "email": user.email,
            "phone_number": user.phone_number,
            "is_verified": user.is_verified,
        }

    return True, f"Your {field} has been verified successfully.", status.HTTP_200_OK, {
        "email": user.email,
        "phone_number": user.phone_number,
    }
