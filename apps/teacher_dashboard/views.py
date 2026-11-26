from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from django.db.models import Count, Q, Sum, IntegerField
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.permissions import HasCustomPermission
from apps.authentication.models import User, UserRole
from apps.courses.models import Category, Course
from apps.lessons.models import Module, Lesson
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


def _calculate_trend(current_value, previous_value):
    return calculate_trend(current_value, previous_value, decimal_places=2, zero_prefix="+")


def _format_money(amount):
    """Format monetary decimal to integer or 2-decimal string."""
    val = Decimal(str(amount or 0))
    if val == val.to_integral():
        return f"{int(val):,}"
    return f"{val:,.2f}"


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

    earnings_categories = []
    for key, display_name in STANDARD_PAYMENT_METHODS:
        cat_amount_dec = method_totals.get(key, Decimal("0"))
        cat_amount = float(cat_amount_dec)
        cat_percent = (
            round(float((cat_amount_dec / total_categorized) * Decimal("100")), 1)
            if total_categorized > 0
            else 0.0
        )
        earnings_categories.append({
            "method": key,
            "display_name": display_name,
            "amount": cat_amount,
            "formatted_amount": _format_money(cat_amount_dec),
            "percentage": cat_percent,
        })
    return earnings_categories


def _check_dashboard_permission(user):
    """Return None if the user may access the dashboard, else a 403 Response."""
    if not (
        user.is_staff
        or user.is_superuser
        or getattr(user, "role", "") in [
            UserRole.TEACHER,
            UserRole.MANAGER,
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        ]
    ):
        return Response(
            {"message": "Permission denied. Staff, Admin or Teacher access required."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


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


# ---------------------------------------------------------------------
# SHARED BUILDERS
# ---------------------------------------------------------------------
def build_header(user, request):
    return {
        "greeting": "Welcome back!",
        "subtitle": "Here’s your latest overview and updates.",
        "current_user": {
            "id": user.id,
            "name": user.get_full_name(),
            "role_display": user.role.replace("_", " ").title() if getattr(user, "role", None) else "Admin",
            "avatar": request.build_absolute_uri(user.profile.profile_picture.url) if getattr(getattr(user, "profile", None), "profile_picture", None) else None,
        },
    }


def build_row_1_financial(request, now):
    """Row 1: Total Earnings, Pending Payments, Earnings by Category, Earnings Statistics (yearly)."""
    first_day_curr_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    first_day_prev_month = (first_day_curr_month - timedelta(days=1)).replace(day=1)
    next_month_start = (first_day_curr_month + timedelta(days=32)).replace(day=1)

    # 1.1 Total Earnings (all-time & monthly trend)
    approved_earnings_all = PaymentSubmission.objects.filter(
        status=PaymentSubmissionStatus.APPROVED
    ).aggregate(total=Sum("amount"))["total"]

    active_enrollment_earnings_all = CourseEnrollment.objects.filter(
        status=EnrollmentStatus.ACTIVE
    ).aggregate(total=Sum("course__price"))["total"]

    total_earnings = (
        approved_earnings_all
        or active_enrollment_earnings_all
        or Decimal("0")
    )

    curr_month_earnings = (
        PaymentSubmission.objects.filter(
            status=PaymentSubmissionStatus.APPROVED,
            submitted_at__gte=first_day_curr_month,
            submitted_at__lt=next_month_start,
        ).aggregate(total=Sum("amount"))["total"]
        or CourseEnrollment.objects.filter(
            status=EnrollmentStatus.ACTIVE,
            granted_at__gte=first_day_curr_month,
            granted_at__lt=next_month_start,
        ).aggregate(total=Sum("course__price"))["total"]
        or Decimal("0")
    )

    prev_month_earnings = (
        PaymentSubmission.objects.filter(
            status=PaymentSubmissionStatus.APPROVED,
            submitted_at__gte=first_day_prev_month,
            submitted_at__lt=first_day_curr_month,
        ).aggregate(total=Sum("amount"))["total"]
        or CourseEnrollment.objects.filter(
            status=EnrollmentStatus.ACTIVE,
            granted_at__gte=first_day_prev_month,
            granted_at__lt=first_day_curr_month,
        ).aggregate(total=Sum("course__price"))["total"]
        or Decimal("0")
    )

    earnings_trend = _calculate_trend(curr_month_earnings, prev_month_earnings)

    # 1.2 Pending Payments
    pending_payments_count = PaymentSubmission.objects.filter(
        status=PaymentSubmissionStatus.PENDING
    ).count()

    # 1.3 Earnings Categories (Breakdown by Payment Method)
    earnings_categories = _build_earnings_categories()

    # 1.4 Earnings Statistics (Yearly filter — ?year=, monthly bar chart)
    target_year = _parse_year(request, now.year)

    monthly_approved = (
        PaymentSubmission.objects.filter(
            status=PaymentSubmissionStatus.APPROVED,
            submitted_at__year=target_year,
        )
        .values("submitted_at__month")
        .annotate(total=Sum("amount"))
    )
    monthly_enrollment_rev = (
        CourseEnrollment.objects.filter(
            status=EnrollmentStatus.ACTIVE,
            granted_at__year=target_year,
        )
        .values("granted_at__month")
        .annotate(total=Sum("course__price"))
    )
    monthly_map = {}
    for row in monthly_approved:
        m = row["submitted_at__month"]
        monthly_map[m] = float(row["total"] or 0)
    for row in monthly_enrollment_rev:
        m = row["granted_at__month"]
        if m not in monthly_map or monthly_map[m] == 0:
            monthly_map[m] = float(row["total"] or 0)

    earnings_statistics = {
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
    }

    return {
        "total_earnings": {
            "value": float(total_earnings),
            "formatted_value": _format_money(total_earnings),
            "trend": earnings_trend,
            "trend_label": "from last month",
        },
        "pending_payment": {
            "value": pending_payments_count,
            "subtext": "Awaiting your response",
            "action_url": "/api/teacher/payments/list/?status=pending",
        },
        "earnings_categories": earnings_categories,
        "earnings_statistics": earnings_statistics,
    }


def build_row_2_academic(request, now):
    """Row 2: Enrolled Students, Active Courses & Modules, Student Categories, Enrollment Statistics (yearly)."""
    first_day_curr_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    first_day_prev_month = (first_day_curr_month - timedelta(days=1)).replace(day=1)
    next_month_start = (first_day_curr_month + timedelta(days=32)).replace(day=1)

    # 2.1 Enrolled Students & Monthly Trend
    total_enrolled_students = CourseEnrollment.objects.filter(
        status=EnrollmentStatus.ACTIVE
    ).count()

    curr_month_enrolled = CourseEnrollment.objects.filter(
        status=EnrollmentStatus.ACTIVE,
        granted_at__gte=first_day_curr_month,
        granted_at__lt=next_month_start,
    ).count()
    prev_month_enrolled = CourseEnrollment.objects.filter(
        status=EnrollmentStatus.ACTIVE,
        granted_at__gte=first_day_prev_month,
        granted_at__lt=first_day_curr_month,
    ).count()
    students_trend = _calculate_trend(curr_month_enrolled, prev_month_enrolled)

    # 2.2 Active Courses & Modules
    published_courses_count = Course.objects.filter(is_published=True).count()
    total_courses_count = Course.objects.count()
    published_modules_count = Module.objects.filter(is_published=True).count()
    total_modules_count = Module.objects.count()

    # 2.3 Students Categories (Educational Level x Group %)
    student_profiles = StudentProfile.objects.all()
    categories_distribution = {}
    group_names = set()
    for category in Category.objects.prefetch_related("subcategories").all():
        level_subset = student_profiles.filter(student_level__icontains=category.name)
        lvl_total = level_subset.count()
        subcategory_distribution = {}
        for subcategory in category.subcategories.all():
            group_names.add(subcategory.name)
            group_count = level_subset.filter(
                student_group__icontains=subcategory.name
            ).count()
            subcategory_distribution[subcategory.name] = (
                round((group_count / lvl_total) * 100, 1) if lvl_total else 0.0
            )
        categories_distribution[category.name] = subcategory_distribution

    # 2.4 Enrollment Statistics (Yearly filter — ?year=, monthly enrollment counts)
    target_year = _parse_year(request, now.year)

    monthly_enrollments = (
        CourseEnrollment.objects.filter(granted_at__year=target_year)
        .values("granted_at__month")
        .annotate(total=Count("id"))
    )
    monthly_map = {row["granted_at__month"]: row["total"] for row in monthly_enrollments}

    enrollment_statistics = {
        "period": "Yearly",
        "year": target_year,
        "monthly_data": [
            {
                "month": MONTH_LABELS[m_idx - 1],
                "month_number": m_idx,
                "count": monthly_map.get(m_idx, 0),
            }
            for m_idx in range(1, 13)
        ],
        "total_year": sum(monthly_map.values()),
    }

    return {
        "enrolled_students": {
            "value": total_enrolled_students,
            "trend": students_trend,
            "trend_label": "from last month",
        },
        "active_courses_modules": {
            "courses_count": published_courses_count,
            "total_courses": total_courses_count,
            "modules_count": total_modules_count,
            "display": f"{published_courses_count} / {total_modules_count} Modules",
            "subtext": "Across all courses",
        },
        "students_categories": {
            "groups": sorted(group_names, key=str.casefold),
            "levels": categories_distribution,
        },
        "enrollment_statistics": enrollment_statistics,
    }


def build_row_3_operations(request, now):
    """Row 3: Pending CQ Grading, Pending Approvals, Daily Workload (monthly), Live Activity Feed."""
    # 3.1 Pending CQ Grading
    pending_cq_grading_count = CQAttempt.objects.filter(
        status=CQAttempt.StatusChoices.PENDING,
        is_submitted=True,
    ).count()

    # 3.2 Pending Approvals
    pending_approvals_count = ApprovalRequest.objects.filter(
        status=ApprovalRequest.ApprovalStatus.PENDING
    ).count()

    # 3.3 Daily Workload Calendar (Monthly filter — ?year=&month=, tasks by day)
    target_year, target_month = _parse_year_month(request, now)
    month_start = datetime(target_year, target_month, 1, tzinfo=now.tzinfo)

    cq_day_counts = (
        CQAttempt.objects.filter(
            submitted_at__year=target_year,
            submitted_at__month=target_month,
            status=CQAttempt.StatusChoices.PENDING,
            is_submitted=True,
        )
        .values("submitted_at__day")
        .annotate(total=Count("id"))
    )
    payment_day_counts = (
        PaymentSubmission.objects.filter(
            submitted_at__year=target_year,
            submitted_at__month=target_month,
            status=PaymentSubmissionStatus.PENDING,
        )
        .values("submitted_at__day")
        .annotate(total=Count("id"))
    )
    approval_day_counts = (
        ApprovalRequest.objects.filter(
            submitted_at__year=target_year,
            submitted_at__month=target_month,
            status=ApprovalRequest.ApprovalStatus.PENDING,
        )
        .values("submitted_at__day")
        .annotate(total=Count("id"))
    )

    workload_by_day = {}
    for row in cq_day_counts:
        workload_by_day[row["submitted_at__day"]] = workload_by_day.get(row["submitted_at__day"], 0) + row["total"]
    for row in payment_day_counts:
        workload_by_day[row["submitted_at__day"]] = workload_by_day.get(row["submitted_at__day"], 0) + row["total"]
    for row in approval_day_counts:
        workload_by_day[row["submitted_at__day"]] = workload_by_day.get(row["submitted_at__day"], 0) + row["total"]

    daily_workload = {
        "month_name": month_start.strftime("%B"),
        "year": target_year,
        "display_title": month_start.strftime("%B %Y"),
        "workload_by_day": workload_by_day,
        "days_header": ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"],
    }

    # 3.4 Live Activity Feed
    recent_activity_logs = ActivityLog.objects.select_related("actor").order_by("-created_at")[:6]
    live_activity_feed = [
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
    ]

    return {
        "pending_cq_grading": {
            "value": pending_cq_grading_count,
            "subtext": "Awaiting your response",
            "action_url": "/api/teacher/mcqs/cq-attempts/?status=pending",
        },
        "pending_approvals": {
            "value": pending_approvals_count,
            "subtext": "Awaiting your response",
            "action_url": "/api/teacher/operations/approvals/?status=pending",
        },
        "daily_workload": daily_workload,
        "live_activity_feed": live_activity_feed,
    }


def build_row_4_performance(request, now):
    """Row 4: Top Selling Courses, Top Student Performers, Platform Insights."""
    # 4.1 Top Selling Courses
    top_courses_qs = Course.objects.select_related(
        "subcategory",
        "subcategory__category",
    ).annotate(
        active_enrolled=Count("enrollments", filter=Q(enrollments__status=EnrollmentStatus.ACTIVE))
    ).order_by("-active_enrolled", "-enrollment_count")[:4]

    top_selling_courses = []
    for course in top_courses_qs:
        cover_url = course.cover_image.url if getattr(course, "cover_image", None) else None
        if cover_url:
            cover_url = request.build_absolute_uri(cover_url)

        category_name = (
            course.subcategory.category.name
            if course.subcategory and course.subcategory.category
            else "Course"
        )
        subcategory_name = (
            course.subcategory.name
            if course.subcategory
            else "General"
        )
        sales_count = course.active_enrolled or course.enrollment_count or 0
        top_selling_courses.append({
            "course_id": course.id,
            "course_name": course.name,
            "cover_image": cover_url,
            "category_name": category_name,
            "subcategory_name": subcategory_name,
            "sales_count": sales_count,
            "price": _format_money(course.price),
            "trend": "+0.02% vs last month",
        })

    # 4.2 Top Student Performers (Leaderboard)
    top_students_qs = (
        User.objects.filter(role=UserRole.STUDENT)
        .select_related("student_profile")
        .annotate(
            total_points=Coalesce(
                Sum("point_transactions__points"),
                0,
                output_field=IntegerField(),
            )
        )
        .order_by("-total_points", "-date_joined")[:5]
    )

    top_student_performers = []
    for rank_idx, student in enumerate(top_students_qs, start=1):
        profile = getattr(student, "student_profile", None)
        profile_pic = getattr(profile, "profile_picture", None)
        pic_url = request.build_absolute_uri(profile_pic.url) if profile_pic else None

        top_student_performers.append({
            "rank": rank_idx,
            "student_id": student.id,
            "full_name": student.get_full_name(),
            "email": student.email or "",
            "avatar": pic_url,
            "points": student.total_points,
            "points_display": f"{student.total_points} Points",
        })

    # 4.3 Platform Insights (Weekly KPIs)
    start_of_week = now - timedelta(days=7)
    prev_week_start = now - timedelta(days=14)

    new_signups_curr = User.objects.filter(date_joined__gte=start_of_week).count()
    new_signups_prev = User.objects.filter(
        date_joined__gte=prev_week_start,
        date_joined__lt=start_of_week,
    ).count()

    active_users_curr = User.objects.filter(last_login__gte=start_of_week).count()
    active_users_prev = User.objects.filter(
        last_login__gte=prev_week_start,
        last_login__lt=start_of_week,
    ).count()

    platform_insights = {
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
            {
                "title": "CQ Grading Response",
                "value": "12 min",
                "trend": "+0.02%",
                "comparison": "vs last week",
            },
            {
                "title": "Course Completion",
                "value": "84.2%",
                "trend": "+0.02%",
                "comparison": "vs last month",
            },
        ],
    }

    return {
        "top_selling_courses": top_selling_courses,
        "top_student_performers": top_student_performers,
        "platform_insights": platform_insights,
    }


def build_summary():
    """Summary counts for compatibility."""
    approved_earnings_all = PaymentSubmission.objects.filter(
        status=PaymentSubmissionStatus.APPROVED
    ).aggregate(total=Sum("amount"))["total"]
    active_enrollment_earnings_all = CourseEnrollment.objects.filter(
        status=EnrollmentStatus.ACTIVE
    ).aggregate(total=Sum("course__price"))["total"]
    total_earnings = (
        approved_earnings_all
        or active_enrollment_earnings_all
        or Decimal("0")
    )

    total_courses_count = Course.objects.count()
    published_courses_count = Course.objects.filter(is_published=True).count()
    total_modules_count = Module.objects.count()
    total_enrolled_students = CourseEnrollment.objects.filter(
        status=EnrollmentStatus.ACTIVE
    ).count()
    pending_payments_count = PaymentSubmission.objects.filter(
        status=PaymentSubmissionStatus.PENDING
    ).count()
    pending_cq_grading_count = CQAttempt.objects.filter(
        status=CQAttempt.StatusChoices.PENDING,
        is_submitted=True,
    ).count()
    pending_approvals_count = ApprovalRequest.objects.filter(
        status=ApprovalRequest.ApprovalStatus.PENDING
    ).count()

    return {
        "total_users": User.objects.count(),
        "total_teachers": TeacherProfile.objects.count(),
        "total_students": StudentProfile.objects.count(),
        "total_courses": total_courses_count,
        "published_courses": published_courses_count,
        "total_modules": total_modules_count,
        "total_lessons": Lesson.objects.count(),
        "total_enrollments": total_enrolled_students,
        "pending_payments": pending_payments_count,
        "pending_cqs": pending_cq_grading_count,
        "pending_approvals": pending_approvals_count,
        "confirmed_revenue": _format_money(total_earnings),
    }


# ---------------------------------------------------------------------
# SPLIT DASHBOARD ENDPOINTS
# ---------------------------------------------------------------------
class AdminDashboardBaseView(APIView):
    """Shared permission check + envelope for the split dashboard endpoints."""

    permission_classes = [IsAuthenticated]
    success_message = "Dashboard data retrieved successfully."

    def get(self, request):
        denied = _check_dashboard_permission(request.user)
        if denied is not None:
            return denied

        now = timezone.now()
        return Response(
            {
                "success": True,
                "message": self.success_message,
                "data": self.build_data(request, now),
            },
            status=status.HTTP_200_OK,
        )

    def build_data(self, request, now):
        raise NotImplementedError


class AdminDashboardFinancialView(AdminDashboardBaseView):
    """
    Row 1 — Financial Overview.
    Includes the header block and the yearly earnings statistics (?year=).
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("analytics.view")]
    success_message = "Teacher dashboard financial data retrieved successfully."

    def build_data(self, request, now):
        return {
            "header": build_header(request.user, request),
            "row_1_financial": build_row_1_financial(request, now),
        }


class AdminDashboardAcademicView(AdminDashboardBaseView):
    """
    Row 2 — Academic & Demographic Overview.
    Enrollment statistics is a yearly filter (?year=), mirroring earnings statistics.
    """
    permission_classes = [IsAuthenticated]
    success_message = "Teacher dashboard academic data retrieved successfully."

    def build_data(self, request, now):
        return {
            "row_2_academic": build_row_2_academic(request, now),
        }


class AdminDashboardOperationsView(AdminDashboardBaseView):
    """
    Row 3 — Operational Tasks & Live Activity.
    Daily workload is a monthly filter (?year=&month=).
    """
    permission_classes = [IsAuthenticated]
    success_message = "Teacher dashboard operations data retrieved successfully."

    def build_data(self, request, now):
        return {
            "row_3_operations": build_row_3_operations(request, now),
        }


class AdminDashboardPerformanceView(AdminDashboardBaseView):
    """
    Row 4 — Performance, Leaderboard & Platform Insights.
    Also carries the summary counts block.
    """
    permission_classes = [IsAuthenticated]
    success_message = "Teacher dashboard performance data retrieved successfully."

    def build_data(self, request, now):
        return {
            "row_4_performance": build_row_4_performance(request, now),
            "summary": build_summary(),
        }
