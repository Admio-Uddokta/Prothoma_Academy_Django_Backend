from datetime import timedelta
import secrets

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authentication.models import OTP, PasswordResetSession, User


OTP_VALIDITY_MINUTES = getattr(settings, "OTP_VALIDITY_MINUTES", 15)
def generate_otp(user, channel=OTP.CHANNEL_EMAIL, pending_contact=""):
    OTP.objects.filter(user=user, is_used=False).delete()
    code = f"{secrets.randbelow(900000) + 100000}"
    expires = timezone.now() + timedelta(minutes=OTP_VALIDITY_MINUTES)
    OTP.objects.create(
        user=user,
        code=code,
        expires_at=expires,
        channel=channel,
        pending_contact=pending_contact,
    )
    return code


def get_valid_otp(user, code, *, channel=None, require_pending_contact=False):
    """Return an unused, unexpired OTP matching the optional channel."""
    filters = {
        "user": user,
        "code": code,
        "is_used": False,
        "expires_at__gt": timezone.now(),
    }
    if channel:
        filters["channel"] = channel
    if require_pending_contact:
        filters["pending_contact__gt"] = ""
    return OTP.objects.filter(**filters).first()


def reset_password_with_token(user, token, new_password):
    """Apply a password reset only when the user's reset token is still valid."""
    session = PasswordResetSession.objects.filter(
        user=user,
        token=token,
        is_used=False,
        expires_at__gt=timezone.now(),
    ).first()
    if session is None:
        return False

    user.set_password(new_password)
    user.save()
    session.is_used = True
    session.save(update_fields=["is_used"])
    return True


def _resolve_contact(contact):
    contact = (contact or "").strip()
    normalized = contact.replace(" ", "").replace("-", "")
    if normalized.startswith("+") or (normalized.isdigit() and 10 <= len(normalized) <= 15):
        return User.objects.filter(phone_number=normalized).first()
    return User.objects.filter(email=contact.lower()).first()


def _rate_limit_key(user, kind, suffix):
    identifier = getattr(user, "email", None) or getattr(user, "phone_number", None) or str(getattr(user, "pk", user))
    return f"otp_{kind}_{str(identifier).lower().strip()}_{suffix}"


def _otp_lock_key(contact):
    return f"otp_lock_{str(contact).lower().strip()}"


def _otp_window_key(contact):
    return f"otp_window_{str(contact).lower().strip()}"


def _otp_daily_key(contact):
    """Generate daily tracking key for OTP attempts."""
    today = timezone.localdate().isoformat()
    return f"otp_daily_{str(contact).lower().strip()}_{today}"


def _is_otp_locked(user_or_contact, kind="send"):
    if isinstance(user_or_contact, str):
        return bool(cache.get(_otp_lock_key(user_or_contact)))
    return bool(cache.get(_rate_limit_key(user_or_contact, kind, "lock")))


def _register_otp_event(user_or_contact, kind="send"):
    window_timeout = getattr(settings, "OTP_WINDOW_SECONDS", getattr(settings, "OTP_ATTEMPT_WINDOW", 300))
    max_attempts = getattr(settings, "OTP_MAX_ATTEMPTS", getattr(settings, "OTP_ATTEMPT_LIMIT", 3))  # Changed default from 5 to 3
    lock_timeout = getattr(settings, "OTP_LOCK_SECONDS", getattr(settings, "OTP_LOCKOUT_SECONDS", 3600))  # Changed from 600 to 3600
    max_daily_attempts = getattr(settings, "OTP_MAX_DAILY_ATTEMPTS", 10)

    if isinstance(user_or_contact, str):
        window_key = _otp_window_key(user_or_contact)
        lock_key = _otp_lock_key(user_or_contact)
        daily_key = _otp_daily_key(user_or_contact)

        # Check daily limit first
        daily_count = cache.get(daily_key, 0)
        if daily_count >= max_daily_attempts:
            cache.set(lock_key, True, timeout=86400)  # Lock for 24 hours
            return False

        # Check window attempts
        attempts = cache.get(window_key, 0) + 1
        cache.set(window_key, attempts, timeout=window_timeout)

        # Update daily counter
        cache.set(daily_key, daily_count + 1, timeout=86400)  # 24 hours

        if attempts >= max_attempts:
            cache.set(lock_key, True, timeout=lock_timeout)
            return False
        return True

    count_key = _rate_limit_key(user_or_contact, kind, "count")
    lock_key = _rate_limit_key(user_or_contact, kind, "lock")
    daily_key = _rate_limit_key(user_or_contact, kind, "daily")

    # Check daily limit for user
    daily_count = cache.get(daily_key, 0)
    if daily_count >= max_daily_attempts:
        cache.set(lock_key, True, timeout=86400)  # Lock for 24 hours
        return False

    # Check window attempts
    attempts = cache.get(count_key, 0) + 1
    cache.set(count_key, attempts, timeout=window_timeout)

    # Update daily counter
    cache.set(daily_key, daily_count + 1, timeout=86400)  # 24 hours

    if attempts >= max_attempts:
        cache.set(lock_key, True, timeout=lock_timeout)
        return False
    return True


def _clear_otp_limits(user_or_contact, *kinds):
    if isinstance(user_or_contact, str):
        cache.delete(_otp_window_key(user_or_contact))
        cache.delete(_otp_lock_key(user_or_contact))
        cache.delete(_otp_daily_key(user_or_contact))
        return
    for kind in (kinds or ["send", "verify"]):
        cache.delete(_rate_limit_key(user_or_contact, kind, "count"))
        cache.delete(_rate_limit_key(user_or_contact, kind, "lock"))
        cache.delete(_rate_limit_key(user_or_contact, kind, "daily"))


def can_attempt_otp(user, kind="send"):
    """
    Check if user is allowed to perform OTP event ('send' or 'verify').
    Registers the attempt and returns True if allowed, False if locked or limit reached.
    """
    if _is_otp_locked(user, kind):
        return False
    return _register_otp_event(user, kind)


def get_tokens_for_user(user):
    """Generate refresh and access tokens with expiration metadata."""
    refresh = RefreshToken.for_user(user)
    access = refresh.access_token
    return {
        "refresh_token": str(refresh),
        "access_token": str(access),
        "access_token_expires_at": timezone.now() + access.lifetime,
        "access_token_expires_in": int(access.lifetime.total_seconds()),
        "refresh_token_expires_at": timezone.now() + refresh.lifetime,
        "refresh_token_expires_in": int(refresh.lifetime.total_seconds()),
    }


def _phone_otp_daily_key(phone):
    today = timezone.localdate().isoformat()
    return f"otp_phone_daily_{phone.strip()}_{today}"


def _phone_otp_hourly_key(phone):
    current_hour = timezone.localtime().strftime("%Y-%m-%d-%H")
    return f"otp_phone_hourly_{phone.strip()}_{current_hour}"


def _phone_otp_cooldown_key(phone):
    return f"otp_phone_cooldown_{phone.strip()}"


def _check_phone_sms_rate_limit(phone):
    """
    Validates Bangladesh SMS safety guards:
    - Cooldown between requests: 60s
    - Hourly limit: 5 SMS / hour
    - Daily limit: 10 SMS / day
    Returns: (is_allowed: bool, error_message: str or None)
    """
    phone = phone.strip()
    if cache.get(_phone_otp_cooldown_key(phone)):
        return False, "Please wait 1 minute before trying again."

    hourly_count = cache.get(_phone_otp_hourly_key(phone), 0)
    if hourly_count >= 5:
        return False, "You have reached the limit of 5 OTPs per hour. Please try again later."

    daily_count = cache.get(_phone_otp_daily_key(phone), 0)
    if daily_count >= 10:
        return False, "You have reached today's OTP limit. Please try again in 24 hours."

    return True, None


def _register_phone_sms_sent(phone):
    """Tracks sent SMS counts across cooldown, hourly, and daily windows."""
    phone = phone.strip()
    cache.set(_phone_otp_cooldown_key(phone), True, timeout=60)
    cache.set(_phone_otp_hourly_key(phone), cache.get(_phone_otp_hourly_key(phone), 0) + 1, timeout=3600)
    cache.set(_phone_otp_daily_key(phone), cache.get(_phone_otp_daily_key(phone), 0) + 1, timeout=86400)


def build_jwt_payload(user, refresh):
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "access_token_expires_seconds": int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds()),
        "refresh_token_expires_seconds": int(refresh.lifetime.total_seconds()),
    }


def api_response(message="Success", status_code=200, success=None, **kwargs):
    """Return a consistent response envelope: success, message, and data."""
    # Accept DRF's conventional ``status=`` keyword while keeping the HTTP
    # status code out of the response body.
    status_code = kwargs.pop("status", status_code)
    if success is None:
        success = status_code < 400

    data = kwargs.pop("data", None)
    errors = kwargs.pop("errors", None)

    # Older call sites pass a response dictionary as the first argument.
    if isinstance(message, dict):
        legacy_payload = message
        message = legacy_payload.get("message")
        if "data" in legacy_payload:
            data = legacy_payload["data"]
        remaining = {
            key: value for key, value in legacy_payload.items()
            if key not in {"message", "data", "status", "status_code", "success"}
        }
        if not success:
            errors = errors or remaining or None
        elif remaining:
            data = {**(data if isinstance(data, dict) else {}), **remaining}

    if message is None:
        message = "Success" if success else "Request failed."

    payload = {"status": bool(success), "success": bool(success), "message": message}
    if kwargs:
        if data is None:
            data = kwargs
            payload["data"] = data
            for k, v in kwargs.items():
                if k not in payload:
                    payload[k] = v
        elif isinstance(data, dict):
            data = {**data, **kwargs}
            payload["data"] = data
            for k, v in data.items():
                if k not in payload:
                    payload[k] = v
        else:
            payload["data"] = data
            for k, v in kwargs.items():
                if k not in payload:
                    payload[k] = v
    else:
        payload["data"] = data
        if isinstance(data, dict):
            for k, v in data.items():
                if k not in payload:
                    payload[k] = v

    if errors is not None:
        payload["errors"] = errors
    return Response(payload, status=status_code)


def api_error(message, status_code=400, errors=None, **kwargs):
    """Standardized API error response helper."""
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
    return Response({"message": message, **kwargs}, status=status_code)


#====================================#
#      Device Parser Helper          #
#====================================#


def parse_device_info(user_agent_str: str):
    """
    Parses a raw user-agent string into (device_name, device_type).
    device_type: 'desktop' | 'mobile' | 'tablet' | 'unknown'
    """
    if not user_agent_str:
        return "Unknown Device", "unknown"
    ua = str(user_agent_str).lower()

    if "ipad" in ua or "tablet" in ua:
        dev_type = "tablet"
    elif "mobi" in ua or "iphone" in ua or "android" in ua:
        dev_type = "mobile"
    else:
        dev_type = "desktop"

    # Operating System
    os_name = "Unknown OS"
    if "iphone" in ua or "ipad" in ua or "ios" in ua:
        os_name = "iOS"
    elif "android" in ua:
        os_name = "Android"
    elif "windows" in ua:
        os_name = "Windows"
    elif "macintosh" in ua or "mac os" in ua:
        os_name = "macOS"
    elif "linux" in ua:
        os_name = "Linux"

    # Browser
    browser_name = "Browser"
    if "edg" in ua:
        browser_name = "Edge"
    elif "opr" in ua or "opera" in ua:
        browser_name = "Opera"
    elif "chrome" in ua or "crios" in ua:
        browser_name = "Chrome"
    elif "firefox" in ua or "fxios" in ua:
        browser_name = "Firefox"
    elif "safari" in ua and "chrome" not in ua:
        browser_name = "Safari"

    device_name = f"{browser_name} on {os_name}"
    return device_name, dev_type
