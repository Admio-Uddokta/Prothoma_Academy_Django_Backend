"""
apps/access_management/navigation.py

Dynamic role- & permission-based sidebar navigation configuration and builder.
Matches the frontend NAV_GROUPS structure (groupTitle, items: name, path, icon, badge).
"""

from apps.access_management.permissions import has_custom_permission
from apps.authentication.models import UserRole
from apps.courses.models import Bundle, Category, Course
from apps.payments.models import PaymentSubmission, PaymentSubmissionStatus

NAV_GROUPS_CONFIG = [
    {
        "groupTitle": "Overview",
        "items": [
            {
                "name": "Dashboard",
                "path": "/dashboard/overview",
                "icon": "LayoutDashboard",
                "permission": None,
                "badge_key": None,
            },
        ],
    },
    {
        "groupTitle": "Monitor",
        "items": [
            {
                "name": "Activity Log",
                "path": "/dashboard/activity-log",
                "icon": "Zap",
                "permission": "activity_log.view",
                "badge_key": None,
            },
            # {
            #     "name": "Earnings & Analytics",
            #     "path": "/dashboard/analytics",
            #     "icon": "TrendingUp",
            #     "permission": ["analytics.view", "payment.view"],
            #     "badge_key": None,
            # },
            # {
            #     "name": "Students",
            #     "path": "/dashboard/students",
            #     "icon": "GraduationCap",
            #     "permission": ["student_monitor.view", "user.view"],
            #     "badge_key": None,
            # },
            # {
            #     "name": "Teacher",
            #     "path": "/dashboard/teachers",
            #     "icon": "Users",
            #     "permission": ["teacher_monitor.view", "user.view"],
            #     "badge_key": None,
            # },
            # {
            #     "name": "Course Insights",
            #     "path": "/dashboard/course-insights",
            #     "icon": "BookOpen",
            #     "permission": ["course_insights.view", "course.view"],
            #     "badge_key": None,
            # },
        ],
    },
    {
        "groupTitle": "Learning Management",
        "items": [
            {
                "name": "Categories",
                "path": "/dashboard/categories",
                "icon": "Grid",
                "permission": "category.view",
                "badge_key": "categories",
            },
            {
                "name": "Courses",
                "path": "/dashboard/courses",
                "icon": "BookOpen",
                "permission": "course.view",
                "badge_key": "courses",
            },
            {
                "name": "Bundles",
                "path": "/dashboard/bundles",
                "icon": "Package",
                "permission": "bundle.view",
                "badge_key": "bundles",
            },
            {
                "name": "CQ grading",
                "path": "/dashboard/cq-grading",
                "icon": "FileCheck",
                "permission": "cq_exam.view",
                "badge_key": "cq_grading",
            },
        ],
    },
    {
        "groupTitle": "Content Management",
        "items": [
            {
                "name": "Reviews",
                "path": "/dashboard/reviews",
                "icon": "Star",
                "permission": "review.view",
                "badge_key": None,
            },
            {
                "name": "Payment Method",
                "path": "/dashboard/payment-methods",
                "icon": "CreditCard",
                "permission": "payment_method.view",
                "badge_key": None,
            },
            # {
            #     "name": "Terms & Policies",
            #     "path": "/dashboard/terms-policies",
            #     "icon": "FileText",
            #     "permission": "terms_policy.view",
            #     "badge_key": None,
            # },
        ],
    },
    {
        "groupTitle": "Access Management",
        "items": [
            {
                "name": "User Management",
                "path": "/dashboard/users",
                "icon": "Users",
                "permission": "user.view",
                "badge_key": None,
            },
            {
                "name": "Manager",
                "path": "/dashboard/managers",
                "icon": "UserCog",
                "permission": "manager.view",
                "badge_key": None,
                "teacher_only": True,
            },
            {
                "name": "Roles & Permissions",
                "path": "/dashboard/roles",
                "icon": "ShieldCheck",
                "permission": "permission.view",
                "badge_key": None,
            },
            {
                "name": "Device Sessions",
                "path": "/dashboard/sessions",
                "icon": "MonitorSmartphone",
                "permission": "device_session.view",
                "badge_key": None,
            },
            {
                "name": "OTPs",
                "path": "/dashboard/otps",
                "icon": "KeyRound",
                "permission": "otp.view",
                "badge_key": None,
            },
        ],
    },
    {
        "groupTitle": "Operations",
        "items": [
            {
                "name": "Enrollments",
                "path": "/dashboard/enrollments",
                "icon": "UserCheck",
                "permission": "enrollment.view",
                "badge_key": None,
            },
            {
                "name": "Payments",
                "path": "/dashboard/payments",
                "icon": "CreditCard",
                "permission": "payment.view",
                "badge_key": "payments",
            },
            {
                "name": "Approvals",
                "path": "/dashboard/approvals",
                "icon": "Hourglass",
                "permission": ["approval.view", "payment.edit"],
                "badge_key": "approvals",
            },
        ],
    },
    {
        "groupTitle": "General",
        "items": [
            {
                "name": "Settings",
                "path": "/dashboard/settings",
                "icon": "Settings",
                "permission": "setting.view",
                "badge_key": None,
            },
            # {
            #     "name": "Help center",
            #     "path": "/dashboard/help-center",
            #     "icon": "HelpCircle",
            #     "permission": None,
            #     "badge_key": None,
            # },
        ],
    },
]


def get_live_badge_counts(user=None) -> dict[str, str]:
    """Calculate live badge counts from database safely matching the Figma UI."""
    badges = {}

    try:
        from apps.courses.models import Category
        cat_count = Category.objects.count()
        if cat_count > 0:
            badges["categories"] = str(cat_count)
    except Exception:
        pass

    try:
        from apps.courses.models import Course
        course_count = Course.objects.filter(is_published=True).count()
        if course_count == 0:
            course_count = Course.objects.count()
        if course_count > 0:
            badges["courses"] = str(course_count)
    except Exception:
        pass

    try:
        from apps.courses.models import Bundle
        bundle_count = Bundle.objects.filter(is_active=True).count()
        if bundle_count == 0:
            bundle_count = Bundle.objects.count()
        if bundle_count > 0:
            badges["bundles"] = str(bundle_count)
    except Exception:
        pass

    try:
        from apps.mcqs.models import CQAttempt
        cq_pending = CQAttempt.objects.filter(status=CQAttempt.StatusChoices.PENDING).count()
        if cq_pending > 0:
            badges["cq_grading"] = str(cq_pending)
    except Exception:
        pass

    try:
        from apps.payments.models import PaymentSubmission, PaymentSubmissionStatus
        pending_payments = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.PENDING).count()
        if pending_payments > 0:
            badges["payments"] = str(pending_payments)
        else:
            total_payments = PaymentSubmission.objects.count()
            if total_payments > 0:
                badges["payments"] = str(total_payments)
    except Exception:
        pass

    try:
        from apps.operations.models import ApprovalRequest
        pending_approvals = ApprovalRequest.objects.filter(
            status=ApprovalRequest.ApprovalStatus.PENDING
        ).count()
        if pending_approvals > 0:
            badges["approvals"] = str(pending_approvals)
    except Exception:
        pass

    return badges


def build_user_navigation(user) -> list[dict]:
    """
    Returns the NAV_GROUPS list filtered according to the user's permissions.
    If an entire group has no accessible items, the group is omitted.
    Each item contains 'name', 'path', 'icon', and optionally 'badge'.
    """
    if not user or not user.is_authenticated:
        return []

    badges = get_live_badge_counts(user)
    filtered_groups = []

    for group in NAV_GROUPS_CONFIG:
        visible_items = []
        for item in group["items"]:
            # Teacher-only items: only genuine teachers see this item, super admin/admin do NOT
            if item.get("teacher_only"):
                is_pure_teacher = (
                    (getattr(user, "role", "") == UserRole.TEACHER or hasattr(user, "teacher_profile"))
                    and not user.is_superuser
                    and getattr(user, "role", "") not in (UserRole.SUPER_ADMIN, UserRole.ADMIN)
                )
                if not is_pure_teacher:
                    continue

            req_perm = item.get("permission")
            # Permission check: If None or user has permission
            if req_perm is None:
                is_visible = True
            elif isinstance(req_perm, (list, tuple, set)):
                is_visible = has_custom_permission(user, *req_perm)
            else:
                is_visible = has_custom_permission(user, req_perm)

            if is_visible:
                nav_item = {
                    "name": item["name"],
                    "path": item["path"],
                    "icon": item["icon"],
                }
                b_key = item.get("badge_key")
                if b_key and b_key in badges:
                    nav_item["badge"] = badges[b_key]
                visible_items.append(nav_item)

        if visible_items:
            filtered_groups.append({
                "groupTitle": group["groupTitle"],
                "items": visible_items,
            })

    return filtered_groups
