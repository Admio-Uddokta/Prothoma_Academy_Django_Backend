"""
apps/operations/services.py

Business logic and service utilities for platform operations.
Provides automatic lifecycle hooks for Approval requests.
"""

from django.utils import timezone
from apps.operations.models import ApprovalRequest
from apps.monitor.utils import log_activity
from apps.authentication.models import UserRole
from apps.notifications.models import NotificationCategory
from apps.notifications.services import notify_role


def resolve_course_and_category(obj):
    """
    Best-effort resolution of (course_name, category_name) from a content object.

    Handles Course, Bundle, and anything with a `course` FK (Module / Lesson /
    MCQ / CQ / Video ...). Returns ("", "") when nothing can be resolved —
    never raises, so approval creation is never blocked by this.
    """
    try:
        if obj is None:
            return "", ""

        from apps.courses.models import Bundle, Course

        # Course instance itself
        if isinstance(obj, Course):
            course = obj
        elif isinstance(obj, Bundle):
            subcategory = getattr(obj, "subcategory", None)
            category = getattr(obj, "category", None) or (subcategory.category if subcategory else None)
            return (obj.name or "")[:255], ((category.name if category else "") or "")[:120]
        else:
            # Module / Lesson / MCQ / CQ / Video typically expose a `course` FK
            course = getattr(obj, "course", None)

        if course is None:
            return "", ""

        subcategory = getattr(course, "subcategory", None)
        category = getattr(subcategory, "category", None) if subcategory is not None else None
        return (course.name or "")[:255], ((category.name if category else "") or "")[:120]
    except Exception:
        return "", ""


def create_approval_request(
    title: str,
    submitted_by,
    request_type: str,
    subtitle: str = "",
    course_name: str = "",
    category_name: str = "",
    reviewer=None,
    reviewer_role: str = "",
    content_payload: dict = None,
    content_object=None,
    request=None,
) -> ApprovalRequest:
    """
    Automatic approval request creator.
    Triggered automatically whenever a teacher or manager creates or updates content
    (Course, Module, Lesson, MCQ, CQ, Video, or Teacher Profile) in their respective workspaces.

    course_name / category_name are auto-resolved from `content_object` when left blank,
    so the Operations approvals table can filter by course/category.
    Does NOT require a manual submission form; seamlessly generates the pending approval
    item and live activity log entry behind the scenes.
    """
    if (not course_name or not category_name) and content_object is not None:
        resolved_course, resolved_category = resolve_course_and_category(content_object)
        course_name = course_name or resolved_course
        category_name = category_name or resolved_category

    approval = ApprovalRequest.objects.create(
        title=title,
        subtitle=subtitle,
        request_type=request_type,
        course_name=(course_name or "")[:255],
        category_name=(category_name or "")[:120],
        submitted_by=submitted_by,
        reviewer=reviewer,
        reviewer_role=reviewer_role,
        status=ApprovalRequest.ApprovalStatus.PENDING,
        content_payload=content_payload or {},
        content_object=content_object,
    )

    # Approval requests are actionable work for platform superadmins. Keep the
    # notification creation alongside the shared request factory so every
    # approval flow (including teacher signup and staged content changes) alerts them.
    notify_role(
        role=UserRole.SUPER_ADMIN,
        title=f"Approval needed: {approval.title}",
        message=f"{submitted_by.get_full_name() or submitted_by.email} submitted a {approval.get_request_type_display().lower()} for approval.",
        category=NotificationCategory.ACADEMIC if request_type in {"course", "bundle", "module", "lesson", "mcq", "cq", "video"} else NotificationCategory.SYSTEM,
        notification_type="approval_request",
        related_object=approval,
    )

    # Automatically record in Activity Log (apps.monitor)
    log_activity(
        request=request,
        actor=submitted_by,
        category="content",
        title=f"Submitted {approval.get_request_type_display()} for approval",
        subtitle=approval.title,
        action="approval.submitted",
        resource="Approvals",
        description=f"{submitted_by.get_full_name() or submitted_by.email} submitted {approval.request_type} '{approval.title}' for review",
        details={"approval_id": approval.id, "type": approval.request_type},
    )

    return approval

