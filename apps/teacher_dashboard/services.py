from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import Count, IntegerField, Q, Sum
from django.db.models.functions import Coalesce

from apps.authentication.models import User, UserRole
from apps.courses.models import Category, Course
from apps.lessons.models import Lesson, Module
from apps.mcqs.models import CQAttempt
from apps.monitor.models import ActivityLog
from apps.operations.models import ApprovalRequest
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.student_dashboard.models import StudentProfile
from apps.teacher_dashboard.models import TeacherProfile
from apps.teacher_dashboard.utils import calculate_trend

MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

STANDARD_PAYMENT_METHODS = [
    ("bkash", "Bkash"),
    ("rocket", "Rocket"),
    ("nagad", "Nogod"),
    ("bank", "Bank"),
]

PAYMENT_METHOD_ALIASES = {
    "bkash": "bkash",
    "b-kash": "bkash",
    "b kash": "bkash",
    "বিকাশ": "bkash",
    "rocket": "rocket",
    "dbbl": "rocket",
    "রকেট": "rocket",
    "nagad": "nagad",
    "nogod": "nagad",
    "নগদ": "nagad",
    "bank": "bank",
    "bank transfer": "bank",
    "bank_transfer": "bank",
    "bank-transfer": "bank",
    "ব্যাংক": "bank",
    "ব্যাংক ট্রান্সফার": "bank",
}

PAYMENT_METHOD_KEYWORDS = (
    ("bkash", ("bkash", "b-kash", "বিকাশ")),
    ("rocket", ("rocket", "dbbl", "রকেট")),
    ("nagad", ("nagad", "nogod", "নগদ")),
    ("bank", ("bank", "ব্যাংক")),
)


def _calculate_trend(current_value, previous_value):
    return calculate_trend(current_value, previous_value, decimal_places=2, zero_prefix="+")


def _format_money(amount):
    """Format monetary decimal to integer or 2-decimal string."""
    val = Decimal(str(amount or 0))
    if val == val.to_integral():
        return f"{int(val):,}"
    return f"{val:,.2f}"


def _parse_year(request, default_year):
    """Parse the ?year= query param (yearly filter). Falls back to default_year."""
    requested_year = request.query_params.get("year")
    try:
        return int(requested_year) if requested_year else default_year
    except (TypeError, ValueError):
        return default_year


def _parse_year_month(request, now):
    """Parse the ?year= and ?month= query params (monthly filter). Falls back to current year/month."""
    year = _parse_year(request, now.year)
    requested_month = request.query_params.get("month")
    try:
        month = int(requested_month) if requested_month else now.month
        if month < 1 or month > 12:
            month = now.month
    except (TypeError, ValueError):
        month = now.month
    return year, month


def _month_boundaries(now):
    """Return (first_day_prev_month, first_day_curr_month, next_month_start)."""
    first_day_curr = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    first_day_prev = (first_day_curr - timedelta(days=1)).replace(day=1)
    next_month_start = (first_day_curr + timedelta(days=32)).replace(day=1)
    return first_day_prev, first_day_curr, next_month_start


def _get_earnings_total(start=None, end=None):
    """Sum approved PaymentSubmissions, falling back to active CourseEnrollment prices."""
    payment_qs = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.APPROVED)
    enrollment_qs = CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE)
    if start is not None:
        payment_qs = payment_qs.filter(submitted_at__gte=start)
        enrollment_qs = enrollment_qs.filter(granted_at__gte=start)
    if end is not None:
        payment_qs = payment_qs.filter(submitted_at__lt=end)
        enrollment_qs = enrollment_qs.filter(granted_at__lt=end)

    return (
        payment_qs.aggregate(total=Sum("amount"))["total"]
        or enrollment_qs.aggregate(total=Sum("course__price"))["total"]
        or Decimal("0")
    )


def _normalize_payment_method(raw_method):
    """Map raw payment_method values (English, Bengali, varying case/whitespace) to a canonical key."""
    cleaned = (raw_method or "").strip().lower()
    if cleaned in PAYMENT_METHOD_ALIASES:
        return PAYMENT_METHOD_ALIASES[cleaned]
    for canonical, keywords in PAYMENT_METHOD_KEYWORDS:
        if any(kw in cleaned for kw in keywords):
            return canonical
    return "other"


def _build_earnings_categories():
    """
    Aggregate approved payment amounts across the 4 standard payment methods
    (bkash, rocket, nagad, bank) using case- and alias-normalized summation.
    Always returns exactly those 4 items.
    """
    method_stats_query = (
        PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.APPROVED)
        .values("payment_method")
        .annotate(total=Sum("amount"))
    )

    method_totals = defaultdict(Decimal)
    for row in method_stats_query:
        amount = Decimal(str(row["total"] or 0))
        if amount > 0:
            key = _normalize_payment_method(row["payment_method"])
            if key != "other":
                method_totals[key] += amount

    total_categorized = sum(method_totals.values(), Decimal("0"))
    return [
        {
            "method": key,
            "display_name": display_name,
            "amount": float(method_totals.get(key, Decimal("0"))),
            "formatted_amount": _format_money(method_totals.get(key, Decimal("0"))),
            "percentage": (
                round(float((method_totals.get(key, Decimal("0")) / total_categorized) * Decimal("100")), 1)
                if total_categorized > 0
                else 0.0
            ),
        }
        for key, display_name in STANDARD_PAYMENT_METHODS
    ]


def _normalize_academic_label(value):
    """Normalize level/group labels by removing spaces, hyphens, underscores, and lowercasing."""
    cleaned = (value or "").strip().lower()
    for ch in (" ", "-", "_"):
        cleaned = cleaned.replace(ch, "")
    return cleaned


def _academic_level_matches(student_level, category_name):
    """Match StudentProfile.student_level against Category.name across formatting & 2/4-digit year variants."""
    norm_level = _normalize_academic_label(student_level)
    norm_cat = _normalize_academic_label(category_name)
    if not norm_level or not norm_cat:
        return False
    if norm_cat in norm_level or norm_level == norm_cat:
        return True
    if len(norm_cat) >= 2 and norm_cat[-2:].isdigit():
        if f"{norm_cat[:-2]}20{norm_cat[-2:]}" in norm_level:
            return True
    return False


def _build_students_categories():
    """
    Build Row 2 students_categories distribution (Educational Level x Group %).
    Uses StudentProfile academic fields first, and falls back to active CourseEnrollment
    course categories/subcategories when profile level/group are blank.
    """
    student_profiles = list(
        StudentProfile.objects.filter(user__role=UserRole.STUDENT)
        .values("user_id", "student_level", "student_group")
    )
    enrollments_by_cat = defaultdict(list)
    for row in CourseEnrollment.objects.filter(
        status=EnrollmentStatus.ACTIVE,
        course__subcategory__isnull=False,
        course__subcategory__category__isnull=False,
    ).values("user_id", "course__subcategory__name", "course__subcategory__category_id"):
        enrollments_by_cat[row["course__subcategory__category_id"]].append(
            (row["user_id"], row["course__subcategory__name"])
        )

    categories_distribution = {}
    group_names = set()

    for category in Category.objects.prefetch_related("subcategories").all():
        subcategories = list(category.subcategories.all())
        group_names.update(sub.name for sub in subcategories)

        counts_by_sub = {sub.name: 0 for sub in subcategories}
        matched_user_ids = set()

        for profile in student_profiles:
            if not _academic_level_matches(profile["student_level"], category.name):
                continue

            norm_group = _normalize_academic_label(profile["student_group"])
            matched_sub_name = None
            if norm_group:
                for sub in subcategories:
                    norm_sub = _normalize_academic_label(sub.name)
                    if norm_sub in norm_group or norm_group == norm_sub:
                        matched_sub_name = sub.name
                        break
            elif len(subcategories) == 1:
                matched_sub_name = subcategories[0].name

            if matched_sub_name:
                counts_by_sub[matched_sub_name] += 1
                matched_user_ids.add(profile["user_id"])

        seen_enrolled_pairs = set()
        for user_id, sub_name in enrollments_by_cat.get(category.id, ()):
            pair = (user_id, sub_name)
            if user_id in matched_user_ids or pair in seen_enrolled_pairs or sub_name not in counts_by_sub:
                continue
            seen_enrolled_pairs.add(pair)
            counts_by_sub[sub_name] += 1

        cat_total = sum(counts_by_sub.values())
        categories_distribution[category.name] = {
            sub.name: round((counts_by_sub[sub.name] / cat_total) * 100, 1) if cat_total else 0.0
            for sub in subcategories
        }

    return {
        "groups": sorted(group_names, key=str.casefold),
        "levels": categories_distribution,
    }


def build_header(user, request):
    profile = getattr(user, "profile", None)
    pic = getattr(profile, "profile_picture", None)
    return {
        "greeting": "Welcome back!",
        "subtitle": "Here’s your latest overview and updates.",
        "current_user": {
            "id": user.id,
            "name": user.get_full_name(),
            "role_display": user.role.replace("_", " ").title() if getattr(user, "role", None) else "Admin",
            "avatar": request.build_absolute_uri(pic.url) if pic else None,
        },
    }


def build_row_1_financial(request, now):
    """Row 1: Total Earnings, Pending Payments, Earnings by Category, Earnings Statistics (yearly)."""
    prev_start, curr_start, next_start = _month_boundaries(now)

    total_earnings = _get_earnings_total()
    curr_month_earnings = _get_earnings_total(start=curr_start, end=next_start)
    prev_month_earnings = _get_earnings_total(start=prev_start, end=curr_start)
    pending_payments_count = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.PENDING).count()

    target_year = _parse_year(request, now.year)
    monthly_approved = (
        PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.APPROVED, submitted_at__year=target_year)
        .values("submitted_at__month")
        .annotate(total=Sum("amount"))
    )
    monthly_enrollment_rev = (
        CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE, granted_at__year=target_year)
        .values("granted_at__month")
        .annotate(total=Sum("course__price"))
    )
    monthly_map = {row["submitted_at__month"]: float(row["total"] or 0) for row in monthly_approved}
    for row in monthly_enrollment_rev:
        m = row["granted_at__month"]
        if monthly_map.get(m, 0) == 0:
            monthly_map[m] = float(row["total"] or 0)

    return {
        "total_earnings": {
            "value": float(total_earnings),
            "formatted_value": _format_money(total_earnings),
            "trend": _calculate_trend(curr_month_earnings, prev_month_earnings),
            "trend_label": "from last month",
        },
        "pending_payment": {
            "value": pending_payments_count,
            "subtext": "Awaiting your response",
            "action_url": "/api/teacher/payments/list/?status=pending",
        },
        "earnings_categories": _build_earnings_categories(),
        "earnings_statistics": {
            "year": target_year,
            "monthly_data": [
                {
                    "month": MONTH_LABELS[m_idx - 1],
                    "month_number": m_idx,
                    "amount": monthly_map.get(m_idx, 0.0),
                    "formatted_amount": _format_money(monthly_map.get(m_idx, 0.0)),
                }
                for m_idx in range(1, 13)
            ],
            "total_year": sum(monthly_map.values()),
            "formatted_total_year": _format_money(sum(monthly_map.values())),
        },
    }


def build_row_2_academic(request, now):
    """Row 2: Enrolled Students, Active Courses & Modules, Student Categories, Enrollment Statistics (yearly)."""
    prev_start, curr_start, next_start = _month_boundaries(now)

    active_enrollments = CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE)
    total_enrolled_students = active_enrollments.count()
    curr_month_enrolled = active_enrollments.filter(granted_at__gte=curr_start, granted_at__lt=next_start).count()
    prev_month_enrolled = active_enrollments.filter(granted_at__gte=prev_start, granted_at__lt=curr_start).count()

    published_courses_count = Course.objects.filter(is_published=True).count()
    total_courses_count = Course.objects.count()
    total_modules_count = Module.objects.count()

    target_year = _parse_year(request, now.year)
    monthly_enrollments = (
        CourseEnrollment.objects.filter(granted_at__year=target_year)
        .values("granted_at__month")
        .annotate(total=Count("id"))
    )
    monthly_map = {row["granted_at__month"]: row["total"] for row in monthly_enrollments}

    return {
        "enrolled_students": {
            "value": total_enrolled_students,
            "trend": _calculate_trend(curr_month_enrolled, prev_month_enrolled),
            "trend_label": "from last month",
        },
        "active_courses_modules": {
            "courses_count": published_courses_count,
            "total_courses": total_courses_count,
            "modules_count": total_modules_count,
            "display": f"{published_courses_count} / {total_modules_count} Modules",
            "subtext": "Across all courses",
        },
        "students_categories": _build_students_categories(),
        "enrollment_statistics": {
            "period": "Yearly",
            "year": target_year,
            "monthly_data": [
                {"month": MONTH_LABELS[m_idx - 1], "month_number": m_idx, "count": monthly_map.get(m_idx, 0)}
                for m_idx in range(1, 13)
            ],
            "total_year": sum(monthly_map.values()),
        },
    }


def build_row_3_operations(request, now):
    """Row 3: Pending CQ Grading, Pending Approvals, Daily Workload (monthly), Live Activity Feed."""
    pending_cq_qs = CQAttempt.objects.filter(status=CQAttempt.StatusChoices.PENDING, is_submitted=True)
    pending_payment_qs = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.PENDING)
    pending_approval_qs = ApprovalRequest.objects.filter(status=ApprovalRequest.ApprovalStatus.PENDING)

    target_year, target_month = _parse_year_month(request, now)
    month_start = datetime(target_year, target_month, 1, tzinfo=now.tzinfo)

    workload_by_day = defaultdict(int)
    for qs in (pending_cq_qs, pending_payment_qs, pending_approval_qs):
        rows = (
            qs.filter(submitted_at__year=target_year, submitted_at__month=target_month)
            .values("submitted_at__day")
            .annotate(total=Count("id"))
        )
        for row in rows:
            workload_by_day[row["submitted_at__day"]] += row["total"]

    recent_activity_logs = ActivityLog.objects.select_related("actor").order_by("-created_at")[:6]
    return {
        "pending_cq_grading": {
            "value": pending_cq_qs.count(),
            "subtext": "Awaiting your response",
            "action_url": "/api/teacher/mcqs/cq-attempts/?status=pending",
        },
        "pending_approvals": {
            "value": pending_approval_qs.count(),
            "subtext": "Awaiting your response",
            "action_url": "/api/teacher/operations/approvals/?status=pending",
        },
        "daily_workload": {
            "month_name": month_start.strftime("%B"),
            "year": target_year,
            "display_title": month_start.strftime("%B %Y"),
            "workload_by_day": dict(workload_by_day),
            "days_header": ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"],
        },
        "live_activity_feed": [
            {
                "id": log.id,
                "title": log.title or log.action or "System Activity",
                "subtitle": log.subtitle or "",
                "category": log.category,
                "time": log.created_at.strftime("%I:%M %p"),
                "date": log.created_at.strftime("%Y-%m-%d"),
                "actor_name": log.actor.get_full_name() if log.actor else "System",
                "actor_role": log.actor_role or (log.actor.role if log.actor else "system"),
            }
            for log in recent_activity_logs
        ],
    }


def build_row_4_performance(request, now):
    """Row 4: Top Selling Courses, Top Student Performers, Platform Insights."""
    top_courses_qs = (
        Course.objects.select_related("subcategory", "subcategory__category")
        .annotate(active_enrolled=Count("enrollments", filter=Q(enrollments__status=EnrollmentStatus.ACTIVE)))
        .order_by("-active_enrolled", "-enrollment_count")[:4]
    )
    top_selling_courses = [
        {
            "course_id": course.id,
            "course_name": course.name,
            "cover_image": request.build_absolute_uri(course.cover_image.url) if getattr(course, "cover_image", None) else None,
            "category_name": course.subcategory.category.name if course.subcategory and course.subcategory.category else "Course",
            "subcategory_name": course.subcategory.name if course.subcategory else "General",
            "sales_count": course.active_enrolled or course.enrollment_count or 0,
            "price": _format_money(course.price),
            "trend": "+0.02% vs last month",
        }
        for course in top_courses_qs
    ]

    top_students_qs = (
        User.objects.filter(role=UserRole.STUDENT)
        .select_related("student_profile")
        .annotate(total_points=Coalesce(Sum("point_transactions__points"), 0, output_field=IntegerField()))
        .order_by("-total_points", "-date_joined")[:5]
    )
    top_student_performers = []
    for rank_idx, student in enumerate(top_students_qs, start=1):
        profile_pic = getattr(getattr(student, "student_profile", None), "profile_picture", None)
        top_student_performers.append({
            "rank": rank_idx,
            "student_id": student.id,
            "full_name": student.get_full_name(),
            "email": student.email or "",
            "avatar": request.build_absolute_uri(profile_pic.url) if profile_pic else None,
            "points": student.total_points,
            "points_display": f"{student.total_points} Points",
        })

    start_of_week = now - timedelta(days=7)
    prev_week_start = now - timedelta(days=14)
    new_signups_curr = User.objects.filter(date_joined__gte=start_of_week).count()
    new_signups_prev = User.objects.filter(date_joined__gte=prev_week_start, date_joined__lt=start_of_week).count()
    active_users_curr = User.objects.filter(last_login__gte=start_of_week).count()
    active_users_prev = User.objects.filter(last_login__gte=prev_week_start, last_login__lt=start_of_week).count()

    return {
        "top_selling_courses": top_selling_courses,
        "top_student_performers": top_student_performers,
        "platform_insights": {
            "period": "Weekly",
            "metrics": [
                {
                    "title": "New Signups",
                    "value": f"{new_signups_curr:,}",
                    "trend": _calculate_trend(new_signups_curr, new_signups_prev),
                    "comparison": "vs last week",
                },
                {
                    "title": "Active Users",
                    "value": f"{active_users_curr:,}",
                    "trend": _calculate_trend(active_users_curr, active_users_prev),
                    "comparison": "vs last week",
                },
                {"title": "CQ Grading Response", "value": "12 min", "trend": "+0.02%", "comparison": "vs last week"},
                {"title": "Course Completion", "value": "84.2%", "trend": "+0.02%", "comparison": "vs last month"},
            ],
        },
    }


def build_summary():
    """Summary counts for compatibility."""
    return {
        "total_users": User.objects.count(),
        "total_teachers": TeacherProfile.objects.count(),
        "total_students": StudentProfile.objects.count(),
        "total_courses": Course.objects.count(),
        "published_courses": Course.objects.filter(is_published=True).count(),
        "total_modules": Module.objects.count(),
        "total_lessons": Lesson.objects.count(),
        "total_enrollments": CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE).count(),
        "pending_payments": PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.PENDING).count(),
        "pending_cqs": CQAttempt.objects.filter(status=CQAttempt.StatusChoices.PENDING, is_submitted=True).count(),
        "pending_approvals": ApprovalRequest.objects.filter(status=ApprovalRequest.ApprovalStatus.PENDING).count(),
        "confirmed_revenue": _format_money(_get_earnings_total()),
    }
