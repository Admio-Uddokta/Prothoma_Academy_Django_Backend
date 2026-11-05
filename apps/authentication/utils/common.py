from datetime import timedelta
import random

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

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
    identifier = getattr(user, "email", None) or getattr(user, "phone_number", None) or str(getattr(user, "pk", user))
    return f"otp_{kind}_{str(identifier).lower().strip()}_{suffix}"


def _otp_lock_key(contact):
    return f"otp_lock_{str(contact).lower().strip()}"


def _otp_window_key(contact):
    return f"otp_window_{str(contact).lower().strip()}"


def _is_otp_locked(user_or_contact, kind="send"):
    if isinstance(user_or_contact, str):
        return bool(cache.get(_otp_lock_key(user_or_contact)))
    return bool(cache.get(_rate_limit_key(user_or_contact, kind, "lock")))


def _register_otp_event(user_or_contact, kind="send"):
    window_timeout = getattr(settings, "OTP_WINDOW_SECONDS", getattr(settings, "OTP_ATTEMPT_WINDOW", 300))
    max_attempts = getattr(settings, "OTP_MAX_ATTEMPTS", getattr(settings, "OTP_ATTEMPT_LIMIT", 5))
    lock_timeout = getattr(settings, "OTP_LOCK_SECONDS", getattr(settings, "OTP_LOCKOUT_SECONDS", 600))

    if isinstance(user_or_contact, str):
        window_key = _otp_window_key(user_or_contact)
        lock_key = _otp_lock_key(user_or_contact)
        attempts = cache.get(window_key, 0) + 1
        cache.set(window_key, attempts, timeout=window_timeout)
        if attempts >= max_attempts:
            cache.set(lock_key, True, timeout=lock_timeout)
            return False
        return True

    count_key = _rate_limit_key(user_or_contact, kind, "count")
    lock_key = _rate_limit_key(user_or_contact, kind, "lock")
    attempts = cache.get(count_key, 0) + 1
    cache.set(count_key, attempts, timeout=window_timeout)
    if attempts >= max_attempts:
        cache.set(lock_key, True, timeout=lock_timeout)
        return False
    return True


def _clear_otp_limits(user_or_contact, *kinds):
    if isinstance(user_or_contact, str):
        cache.delete(_otp_window_key(user_or_contact))
        cache.delete(_otp_lock_key(user_or_contact))
        return
    for kind in (kinds or ["send", "verify"]):
        cache.delete(_rate_limit_key(user_or_contact, kind, "count"))
        cache.delete(_rate_limit_key(user_or_contact, kind, "lock"))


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
        "expires_in": int(access.lifetime.total_seconds()),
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
        return False, "অনুগ্রহ করে ১ মিনিট অপেক্ষা করে পুনরায় চেষ্টা করুন।"

    hourly_count = cache.get(_phone_otp_hourly_key(phone), 0)
    if hourly_count >= 5:
        return False, "এক ঘণ্টায় সর্বোচ্চ ৫টি OTP পাঠানো সম্ভব। অনুগ্রহ করে পরে চেষ্টা করুন।"

    daily_count = cache.get(_phone_otp_daily_key(phone), 0)
    if daily_count >= 10:
        return False, "আজকের জন্য OTP সীমা শেষ হয়ে গেছে। অনুগ্রহ করে ২৪ ঘণ্টা পর চেষ্টা করুন।"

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


def api_response(message="Success", status_code=200, success=True, **kwargs):
    """Standardized API response helper."""
    payload = {"status": success, "status_code": status_code, "message": message}
    payload.update(kwargs)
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
