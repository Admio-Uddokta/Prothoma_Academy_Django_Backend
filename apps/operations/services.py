"""
apps/operations/services.py

Business logic and service utilities for platform operations.
Provides automatic lifecycle hooks for Approval requests.
"""

from django.utils import timezone
from apps.operations.models import ApprovalRequest
from apps.monitor.utils import log_activity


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

    Does NOT require a manual submission form; seamlessly generates the pending approval
    item and live activity log entry behind the scenes.
    """
    approval = ApprovalRequest.objects.create(
        title=title,
        subtitle=subtitle,
        request_type=request_type,
        course_name=course_name,
        category_name=category_name,
        submitted_by=submitted_by,
        reviewer=reviewer,
        reviewer_role=reviewer_role,
        status=ApprovalRequest.ApprovalStatus.PENDING,
        content_payload=content_payload or {},
        content_object=content_object,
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

