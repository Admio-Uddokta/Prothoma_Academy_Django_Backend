from datetime import timedelta
import random

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.authentication.models import OTP, User


def generate_otp(user, channel=OTP.CHANNEL_EMAIL, pending_contact=""):
    OTP.objects.filter(user=user, is_used=False).delete()
    code = f"{random.randint(100000, 999999)}"
    expires = timezone.now() + timedelta(minutes=15)
    OTP.objects.create(
        user=user,
        code=code,
        expires_at=expires,
        channel=channel,
        pending_contact=pending_contact,
    )
    return code


def _resolve_contact(contact):
    contact = (contact or "").strip()
    normalized = contact.replace(" ", "").replace("-", "")
    if normalized.startswith("+") or (normalized.isdigit() and 10 <= len(normalized) <= 15):
        return User.objects.filter(phone_number=normalized).first()
    return User.objects.filter(email=contact.lower()).first()


def _rate_limit_key(user, kind, suffix):
    return f"auth:otp:{kind}:{user.pk}:{suffix}"


def _rate_limit_config(kind):
    if kind == "verify":
        return (
            getattr(settings, "OTP_ATTEMPT_WINDOW", 300),
            getattr(settings, "OTP_ATTEMPT_LIMIT", 5),
            getattr(settings, "OTP_LOCKOUT_SECONDS", 600),
        )
    return (
        getattr(settings, "OTP_RESEND_WINDOW", 900),
        getattr(settings, "OTP_RESEND_LIMIT", 3),
        getattr(settings, "OTP_LOCKOUT_SECONDS", 600),
    )


def _is_otp_locked(user, kind):
    return bool(cache.get(_rate_limit_key(user, kind, "lock")))


def _register_otp_event(user, kind):
    window, limit, lockout = _rate_limit_config(kind)
    lock_key = _rate_limit_key(user, kind, "lock")
    count_key = _rate_limit_key(user, kind, "count")

    if cache.get(lock_key):
        return False

    count = int(cache.get(count_key) or 0) + 1
    cache.set(count_key, count, timeout=window)
    if count > limit:
        cache.set(lock_key, True, timeout=lockout)
        cache.delete(count_key)
        return False
    return True


def _clear_otp_limits(user, *kinds):
    for kind in kinds:
        cache.delete(_rate_limit_key(user, kind, "count"))
        cache.delete(_rate_limit_key(user, kind, "lock"))


def can_attempt_otp(user, kind):
    """
    Check if user is allowed to perform OTP event ('send' or 'verify').
    Registers the attempt and returns True if allowed, False if locked or limit reached.
    """
    if _is_otp_locked(user, kind):
        return False
    return _register_otp_event(user, kind)


def get_tokens_for_user(user):
    """Generate refresh and access tokens with expiration metadata."""
    from rest_framework_simplejwt.tokens import RefreshToken

    refresh = RefreshToken.for_user(user)
    access = refresh.access_token
    return {
        "refresh_token": str(refresh),
        "access_token": str(access),
        "access_token_expires_at": timezone.now() + access.lifetime,
        "expires_in": int(access.lifetime.total_seconds()),
    }


def api_response(message, status_code=200, success=True, **kwargs):
    """Standardized API response helper."""
    from rest_framework.response import Response

    payload = {"status": success, "status_code": status_code, "message": message}
    payload.update(kwargs)
    return Response(payload, status=status_code)


def api_error(message, status_code=400, errors=None, **kwargs):
    """Standardized API error response helper."""
    from rest_framework.response import Response

    payload = {"status": False, "status_code": status_code, "message": message}
    if errors is not None:
        if isinstance(errors, dict):
            payload.update(errors)
        payload["errors"] = errors
    elif isinstance(message, dict):
        payload.update(message)
        payload["errors"] = message
    payload.update(kwargs)
    return Response(payload, status=status_code)


#====================================#
#      Student Message Response      #
#====================================#


def msg_response(message, status_code=200, **kwargs):
    """Simple message response helper {"message": message, **kwargs}."""
    from rest_framework.response import Response

    return Response({"message": message, **kwargs}, status=status_code)



