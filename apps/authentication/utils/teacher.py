import logging
import mimetypes
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import urlopen

from django.core.files.base import ContentFile
from django.core.mail import send_mail
from django.conf import settings

from apps.authentication.models import OTP
from apps.authentication.sms import send_otp_sms
from apps.authentication.utils.common import (
    OTP_VALIDITY_MINUTES,
    _is_otp_locked,
    _register_otp_event,
    generate_otp,
)


logger = logging.getLogger(__name__)


def send_verification_email(user, otp_code, recipient=None):
    subject = "Verify your Teacher Account"
    html_message = f"""
            Hello {user.get_full_name() or user.email},

            Welcome!

            Your email verification OTP is:

            {otp_code}

            This OTP is valid for {OTP_VALIDITY_MINUTES} minutes.

            If you did not create this account, please ignore this email.

            Thanks,
            {settings.SITE_NAME}
            """
    return send_mail(
        subject=subject,
        message=html_message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[recipient or user.email],
        fail_silently=False,
    )


def forgot_password_email(user, otp_code):
    subject = "Reset Your Password"
    html_message = f"""
            Hello {user.get_full_name() or user.email},

            Your password reset OTP is:

            {otp_code}

            This OTP is valid for {OTP_VALIDITY_MINUTES} minutes.

            If you did not request this, please ignore this email.

            Thanks,
            {settings.SITE_NAME}
            """
    return send_mail(
        subject=subject,
        message=html_message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        html_message=html_message,
        fail_silently=False,
    )


def send_security_otp_email(user, otp_code, recipient=None):
    subject = f"Security Verification Code - {settings.SITE_NAME}"
    html_message = f"""
            Hello {user.get_full_name() or user.email},

            Your security verification OTP to update your contact information is:

            {otp_code}

            This OTP is valid for {OTP_VALIDITY_MINUTES} minutes.

            If you did not request this change, please ignore this email or secure your account.

            Thanks,
            {settings.SITE_NAME}
            """
    return send_mail(
        subject=subject,
        message=html_message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[recipient or user.email],
        html_message=html_message,
        fail_silently=False,
    )


def _save_remote_image_to_field(field_file, image_url, filename_prefix):
    if not image_url:
        return False

    try:
        with urlopen(image_url, timeout=10) as response:
            content = response.read()
            content_type = (response.headers.get("Content-Type") or "").split(";")[0].strip()
    except (URLError, ValueError, TimeoutError, OSError) as exc:
        logger.warning("Unable to fetch remote profile image from %s: %s", image_url, exc)
        return False

    extension = mimetypes.guess_extension(content_type) or ".jpg"
    parsed = urlparse(image_url)
    filename = f"{filename_prefix}{extension}"
    if parsed.path:
        basename = parsed.path.rsplit("/", 1)[-1]
        if "." in basename:
            filename = basename

    try:
        field_file.save(filename, ContentFile(content), save=False)
        return True
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.warning("Unable to attach remote profile image %s: %s", image_url, exc)
        return False


def _apply_google_profile(user, profile, *, full_name="", address=None, profile_picture_url=""):
    updated_user_fields = []
    if full_name and user.full_name != full_name:
        user.full_name = full_name
        updated_user_fields.append("full_name")
    if not user.is_active:
        user.is_active = True
        updated_user_fields.append("is_active")
    if not user.is_verified:
        user.is_verified = True
        updated_user_fields.append("is_verified")
    if updated_user_fields:
        user.save(update_fields=updated_user_fields)

    profile_changed = False
    if full_name and getattr(profile, "full_name", "") != full_name:
        profile.full_name = full_name
        profile_changed = True
    if address is not None and hasattr(profile, "address") and getattr(profile, "address", "") != address:
        profile.address = address
        profile_changed = True

    if profile_picture_url and hasattr(profile, "profile_picture") and not profile.profile_picture:
        profile_changed = _save_remote_image_to_field(
            profile.profile_picture,
            profile_picture_url,
            f"profile_{user.pk}",
        ) or profile_changed

    if profile_changed:
        profile.save()

    return profile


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



