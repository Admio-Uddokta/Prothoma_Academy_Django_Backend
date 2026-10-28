"""
apps/access_management/utils.py

Helper utilities for Access Management app: IP extraction and Activity Logging.
"""

from apps.access_management.models import AdminActivityLog


def get_client_ip(request) -> str:
    """Extract client IP address from request headers."""
    if not request:
        return ""
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR") or ""


def log_admin_activity(request, action: str, resource: str, description: str = "", details: dict = None) -> AdminActivityLog:
    """
    Log an administrative activity (Figma: Access Management -> Activity log).
    Safe to call; will not raise exception if logging fails.
    """
    actor = request.user if request and getattr(request, "user", None) and request.user.is_authenticated else None
    ip_addr = get_client_ip(request)

    try:
        return AdminActivityLog.objects.create(
            actor=actor,
            action=action,
            resource=resource,
            description=description,
            details=details or {},
            ip_address=ip_addr,
        )
    except Exception:
        # Logging should never crash the main operation
        return None
