"""
apps/access_management/navigation.py

Dynamic role- & permission-based sidebar navigation configuration and builder.
Matches the frontend NAV_GROUPS structure (groupTitle, items: name, path, icon, badge).
"""

from apps.access_management.permissions import has_custom_permission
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
                "icon": "History",
                "permission": "activity_log.view",
                "badge_key": None,
            },
            # {
            #     "name": "Earnings & Analytics",
            #     "path": "/dashboard/analytics",
            #     "icon": "TrendingUp",
            #     "permission": "payment.view",
            #     "badge_key": "analytics",
            # },
            # {
            #     "name": "Students",
            #     "path": "/dashboard/students",
            #     "icon": "GraduationCap",
            #     "permission": "user.view",
            #     "badge_key": "students",
            # },
            # {
            #     "name": "Teacher",
            #     "path": "/dashboard/teachers",
            #     "icon": "Users",
            #     "permission": "user.view",
            #     "badge_key": "teachers",
            # },
            # {
            #     "name": "Course Insights",
            #     "path": "/dashboard/course-insights",
            #     "icon": "BookOpen",
            #     "permission": "course.view",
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
                "icon": "MessageSquareQuote",
                "permission": "review.view",
                "badge_key": "reviews",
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
                "badge_key": "users",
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
                "badge_key": "sessions",
            },
            {
                "name": "OTPs",
                "path": "/dashboard/otps",
                "icon": "KeyRound",
                "permission": "otp.view",
                "badge_key": "otps",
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
                "badge_key": "enrollments",
            },
            {
                "name": "Payments",
                "path": "/dashboard/payments",
                "icon": "Wallet",
                "permission": "payment.view",
                "badge_key": "payments",
            },
            {
                "name": "Approvals",
                "path": "/dashboard/approvals",
                "icon": "Hourglass",
                "permission": "payment.edit",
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
    """Calculate live badge counts from database safely."""
    badges = {}

    try:
        from apps.mcqs.models import CQAttempt
        cq_pending = CQAttempt.objects.filter(status=CQAttempt.StatusChoices.PENDING).count()
        if cq_pending > 0:
            badges["cq_grading"] = str(cq_pending)
    except Exception:
        pass

    try:
        cat_count = Category.objects.count()
        if cat_count > 0:
            badges["categories"] = str(cat_count)
    except Exception:
        pass

    try:
        course_count = Course.objects.filter(is_published=True).count()
        if course_count > 0:
            badges["courses"] = str(course_count)
    except Exception:
        pass

    try:
        bundle_count = Bundle.objects.filter(is_active=True).count()
        if bundle_count > 0:
            badges["bundles"] = str(bundle_count)
    except Exception:
        pass

    # try:
    #     from apps.reviews.models import Review
    #     rev_count = Review.objects.count()
    #     if rev_count > 0:
    #         badges["reviews"] = str(rev_count)
    # except Exception:
    #     pass

    # try:
    #     from apps.authentication.models import User, UserRole
    #     user_count = User.objects.filter(is_active=True).count()
    #     if user_count > 0:
    #         badges["users"] = str(user_count)

    #     student_count = User.objects.filter(role=UserRole.STUDENT, is_active=True).count()
    #     if student_count > 0:
    #         badges["students"] = str(student_count)

    #     teacher_count = User.objects.filter(role=UserRole.TEACHER, is_active=True).count()
    #     if teacher_count > 0:
    #         badges["teachers"] = str(teacher_count)
    # except Exception:
    #     pass

    # try:
    #     from apps.student_dashboard.models import StudentDeviceSession
    #     from django.utils import timezone
    #     session_count = StudentDeviceSession.objects.filter(expires_at__gt=timezone.now()).count()
    #     if session_count > 0:
    #         badges["sessions"] = str(session_count)
    # except Exception:
    #     pass

    # try:
    #     from apps.authentication.models import OTP
    #     from django.utils import timezone
    #     otp_count = OTP.objects.filter(is_used=False, expires_at__gt=timezone.now()).count()
    #     if otp_count > 0:
    #         badges["otps"] = str(otp_count)
    # except Exception:
    #     pass

    try:
        # enroll_count = CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE).count()
        # if enroll_count > 0:
        #     badges["enrollments"] = str(enroll_count)

        pending_approvals = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.SUBMITTED).count()
        if pending_approvals > 0:
            badges["approvals"] = str(pending_approvals)

        pay_count = PaymentSubmission.objects.count()
        if pay_count > 0:
            badges["payments"] = str(pay_count)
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
            req_perm = item.get("permission")
            # Permission check: If None or user has permission
            if req_perm is None or has_custom_permission(user, req_perm):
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
