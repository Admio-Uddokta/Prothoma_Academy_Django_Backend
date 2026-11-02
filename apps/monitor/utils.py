"""
apps/monitor/utils.py

Helper utilities for Monitor app: Client IP extraction and Universal Activity Logging.
Matches Figma: MONITOR -> Activity Log #1213:2676 / #849:6558.
"""

from apps.monitor.models import ActivityLog


def get_client_ip(request) -> str:
    """Extract client IP address from request headers."""
    if not request:
        return ""
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR") or ""


def log_activity(
    request=None,
    actor=None,
    actor_role: str = "",
    category: str = "",
    title: str = "",
    subtitle: str = "",
    action: str = "",
    resource: str = "",
    description: str = "",
    details: dict = None,
    ip_address: str = None,
) -> ActivityLog:
    """
    Universal activity logger for Prothoma Academy (Figma: MONITOR -> Activity Log #1213:2676 / #849:6558).
    Can be called with either a Django request or a direct actor User instance.
    Safe to call; will never raise an unhandled exception or break the calling operation.
    """
    if actor is None and request and getattr(request, "user", None) and request.user.is_authenticated:
        actor = request.user

    if not actor_role and actor:
        actor_role = getattr(actor, "role", "") or "system"
    elif not actor_role and not actor:
        actor_role = "system"

    if not ip_address and request:
        ip_address = get_client_ip(request)

    if not title:
        title = description or (f"{action} on {resource}" if (action or resource) else "Platform Activity")

    if not category:
        # Infer functional category if not specified
        res_lower = (resource or "").lower()
        act_lower = (action or "").lower()
        if any(k in res_lower or k in act_lower for k in ["payment", "bkash", "nagad", "rocket", "invoice"]):
            category = ActivityLog.EventCategory.PAYMENT
        elif any(k in res_lower or k in act_lower for k in ["course", "enroll", "module", "lesson", "streak", "exam", "quiz"]):
            category = ActivityLog.EventCategory.ACADEMIC
        elif any(k in res_lower or k in act_lower for k in ["permission", "role", "session", "otp", "security"]):
            category = ActivityLog.EventCategory.SECURITY
        elif any(k in res_lower or k in act_lower for k in ["teacher", "user", "manager", "signup", "register"]):
            category = ActivityLog.EventCategory.USER
        elif any(k in res_lower or k in act_lower for k in ["publish", "content", "bundle", "category"]):
            category = ActivityLog.EventCategory.CONTENT
        else:
            category = ActivityLog.EventCategory.OPERATIONS

    try:
        return ActivityLog.objects.create(
            actor=actor,
            actor_role=actor_role,
            category=category,
            title=title,
            subtitle=subtitle,
            action=action or title.lower().replace(" ", "."),
            resource=resource or category.capitalize(),
            description=description or title,
            details=details or {},
            ip_address=ip_address or "",
        )
    except Exception:
        # Logging should never crash the main operation
        return None


def log_admin_activity(request, action: str, resource: str, description: str = "", details: dict = None) -> ActivityLog:
    """
    Backwards-compatible wrapper for administrative actions.
    """
    return log_activity(
        request=request,
        action=action,
        resource=resource,
        description=description,
        title=description or f"{action} on {resource}",
        category=ActivityLog.EventCategory.SECURITY,
        details=details,
    )

