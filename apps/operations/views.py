from apps.operations.models import ApprovalRequest
from apps.operations.serializers import (
    ApprovalRequestListSerializer,
    ApprovalRequestDetailSerializer,
    ApprovalReviewActionSerializer,
)
from apps.monitor.utils import log_activity
from datetime import timedelta
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.authentication.models import User, UserRole
from apps.courses.models import Course
from apps.authentication.utils.common import api_error, api_response
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.access_management.permissions import (
    HasCustomPermission,
    has_custom_permission,
)
from apps.access_management.common import _paginate
from apps.operations.serializers import (
    AdminPaymentSubmissionSerializer,
    AdminPaymentReviewActionSerializer,
    AdminManualEnrollmentSerializer,
    AdminCreateManualEnrollmentSerializer,
    AdminStudentSearchSerializer,
    AdminCourseLookupSerializer,
)


def _calculate_trend(current_count, previous_count):
    """Calculate percentage change between current month and previous month."""
    if previous_count == 0:
        if current_count > 0:
            return "+100.0%"
        return "0.0%"
    change = ((current_count - previous_count) / previous_count) * 100
    prefix = "+" if change >= 0 else ""
    return f"{prefix}{change:.1f}%"


# ==============================================================================
# PAYMENTS & APPROVALS VIEWS (Figma: OPERATIONS -> Payments / Approvals)
# ==============================================================================

class AdminPaymentApprovalListView(APIView):
    """
    List payment submissions with rich filtering, search, and pagination.
    Matches Figma:
    - OPERATIONS -> Payments (#1027:8322)
    - KPI cards, Search, Course/Category/Method/Status/Date filters, and Data Table
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("payment.view")]

    def get(self, request):
        queryset = (
            PaymentSubmission.objects
            .select_related("user", "course", "course__subcategory__category", "reviewed_by")
            .order_by("-submitted_at")
        )

        # Filter: Status (pending, approved, rejected)
        status_param = request.query_params.get("status")
        if status_param:
            queryset = queryset.filter(status__iexact=status_param.strip())

        # Filter: Payment Method (bkash, nagad, rocket, upay, bangla_qr, etc.)
        method_param = request.query_params.get("payment_method") or request.query_params.get("method")
        if method_param:
            queryset = queryset.filter(payment_method__iexact=method_param.strip())

        # Filter: Course ID
        course_param = request.query_params.get("course_id") or request.query_params.get("course")
        if course_param and str(course_param).isdigit():
            queryset = queryset.filter(course_id=int(course_param))

        # Filter: Category ID
        category_param = request.query_params.get("category_id") or request.query_params.get("category")
        if category_param and str(category_param).isdigit():
            queryset = queryset.filter(course__subcategory__category_id=int(category_param))

        # Filter: Subcategory ID
        subcategory_param = request.query_params.get("subcategory_id") or request.query_params.get("subcategory")
        if subcategory_param and str(subcategory_param).isdigit():
            queryset = queryset.filter(course__subcategory_id=int(subcategory_param))

        # Filter: Date range
        date_from = request.query_params.get("date_from")
        if date_from:
            queryset = queryset.filter(submitted_at__date__gte=date_from)
        date_to = request.query_params.get("date_to")
        if date_to:
            queryset = queryset.filter(submitted_at__date__lte=date_to)

        payment_id = request.query_params.get("id") or request.query_params.get("payment_id")
        if payment_id and str(payment_id).isdigit():
            queryset = queryset.filter(id=int(payment_id))

        user_id = request.query_params.get("user_id")
        if user_id and str(user_id).isdigit():
            queryset = queryset.filter(user_id=int(user_id))

        # Search: Name, Email, Phone number, Transaction ID, Sender phone, ID
        search_query = request.query_params.get("search") or request.query_params.get("q")
        if search_query:
            q_clean = search_query.strip()
            search_q = (
                Q(user__email__icontains=q_clean)
                | Q(user__phone_number__icontains=q_clean)
                | Q(user__student_profile__full_name__icontains=q_clean)
                | Q(user__teacher_profile__full_name__icontains=q_clean)
                | Q(transaction_id__icontains=q_clean)
                | Q(bkash_phone_number__icontains=q_clean)
            )
            if q_clean.isdigit():
                q_id = int(q_clean)
                search_q |= Q(id=q_id) | Q(user_id=q_id)
            queryset = queryset.filter(search_q)

        items, pagination = _paginate(request, queryset, default_limit=15)
        return api_response(
            message="Payment list retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=AdminPaymentSubmissionSerializer(items, many=True, context={"request": request}).data,
            pagination=pagination,
        )


class AdminPaymentStatsView(APIView):
    """
    KPI summary statistics for Operations -> Payments header cards:
    - Total Payment
    - Pending Payment
    - Approved Payment
    - Rejected Payment
    Includes current month counts and month-over-month trend percentages.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("payment.view")]

    def get(self, request):
        now = timezone.now()
        first_day_current_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        first_day_prev_month = (first_day_current_month - timedelta(days=1)).replace(day=1)

        total_all = PaymentSubmission.objects.count()
        pending_all = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.PENDING).count()
        approved_all = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.APPROVED).count()
        rejected_all = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.REJECTED).count()

        # Monthly trends
        total_curr = PaymentSubmission.objects.filter(submitted_at__gte=first_day_current_month).count()
        total_prev = PaymentSubmission.objects.filter(submitted_at__gte=first_day_prev_month, submitted_at__lt=first_day_current_month).count()

        pending_curr = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.PENDING, submitted_at__gte=first_day_current_month).count()
        pending_prev = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.PENDING, submitted_at__gte=first_day_prev_month, submitted_at__lt=first_day_current_month).count()

        approved_curr = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.APPROVED, submitted_at__gte=first_day_current_month).count()
        approved_prev = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.APPROVED, submitted_at__gte=first_day_prev_month, submitted_at__lt=first_day_current_month).count()

        rejected_curr = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.REJECTED, submitted_at__gte=first_day_current_month).count()
        rejected_prev = PaymentSubmission.objects.filter(status=PaymentSubmissionStatus.REJECTED, submitted_at__gte=first_day_prev_month, submitted_at__lt=first_day_current_month).count()

        stats_data = {
            "total_payments": {
                "count": total_all,
                "trend": _calculate_trend(total_curr, total_prev),
                "label": "from last month",
            },
            "pending_payments": {
                "count": pending_all,
                "trend": _calculate_trend(pending_curr, pending_prev),
                "label": "from last month",
            },
            "approved_payments": {
                "count": approved_all,
                "trend": _calculate_trend(approved_curr, approved_prev),
                "label": "from last month",
            },
            "rejected_payments": {
                "count": rejected_all,
                "trend": _calculate_trend(rejected_curr, rejected_prev),
                "label": "from last month",
            },
        }

        return api_response(
            message="Payment statistics retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=stats_data,
        )

        return api_response(
            message="Payment statistics retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=stats_data,
            **stats_data,
        )


class AdminPaymentApprovalActionView(APIView):
    """
    Retrieve details (GET) or review (POST) a payment submission.
    Matches Figma:
    - Review Payment Modal (#963:23967)
    - view Payment Modal (#1175:12568)
    - Reject Payment Modal (#963:24349)
    """
    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated(), HasCustomPermission("payment.view")]
        return [IsAuthenticated(), HasCustomPermission("payment.edit")]

    def get(self, request, pk):
        submission = get_object_or_404(
            PaymentSubmission.objects.select_related("user", "course", "course__subcategory__category", "reviewed_by"),
            pk=pk,
        )
        return api_response(
            message="Payment submission details retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=AdminPaymentSubmissionSerializer(submission, context={"request": request}).data,
        )

    def post(self, request, pk):
        submission = get_object_or_404(PaymentSubmission, pk=pk)
        serializer = AdminPaymentReviewActionSerializer(
            data=request.data,
            context={"request": request, "submission": submission},
        )
        if not serializer.is_valid():
            return api_error(
                message="Invalid review data.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        submission, msg = serializer.save()
        return api_response(
            message=msg,
            status_code=status.HTTP_200_OK,
            data=AdminPaymentSubmissionSerializer(submission, context={"request": request}).data,
        )


class AdminPaymentApproveView(APIView):
    """
    Direct Approve endpoint: POST /api/operations/payments/<id>/approve/
    Matches Figma Review Payment Modal 'Approve' button.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("payment.edit")]

    def post(self, request, pk):
        submission = get_object_or_404(PaymentSubmission, pk=pk)
        serializer = AdminPaymentReviewActionSerializer(
            data={"action": "approve"},
            context={"request": request, "submission": submission},
        )
        if not serializer.is_valid():
            return api_error(
                message="Unable to approve payment.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        submission, msg = serializer.save()
        return api_response(
            message=msg,
            status_code=status.HTTP_200_OK,
            data=AdminPaymentSubmissionSerializer(submission, context={"request": request}).data,
        )


class AdminPaymentRejectView(APIView):
    """
    Direct Reject endpoint: POST /api/operations/payments/<id>/reject/
    Matches Figma Reject Payment Modal 'Confirm REJECTion' button.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("payment.edit")]

    def post(self, request, pk):
        submission = get_object_or_404(PaymentSubmission, pk=pk)
        rejection_reason = request.data.get("rejection_reason", "")
        serializer = AdminPaymentReviewActionSerializer(
            data={"action": "reject", "rejection_reason": rejection_reason},
            context={"request": request, "submission": submission},
        )
        if not serializer.is_valid():
            return api_error(
                message="Unable to reject payment.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        submission, msg = serializer.save()
        return api_response(
            message=msg,
            status_code=status.HTTP_200_OK,
            data=AdminPaymentSubmissionSerializer(submission, context={"request": request}).data,
        )


# ==============================================================================
# ENROLLMENTS VIEWS (Figma: OPERATIONS -> Enrollments)
# ==============================================================================

class AdminManualEnrollmentListView(APIView):
    """
    GET: List active/revoked/pending course enrollments with search, filters & pagination.
    POST: Create manual enrollment for a student.
    Matches Figma:
    - OPERATIONS -> Enrollments (#1027:8979)
    - Add Manual Enrollment (#1027:5633)
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("enrollment.view")]

    def get(self, request):
        queryset = (
            CourseEnrollment.objects
            .select_related(
                "user",
                "user__student_profile",
                "course",
                "course__subcategory__category",
                "granted_by",
            )
            .order_by("-granted_at")
        )

        # Filter: Status (active, pending, revoked)
        status_param = request.query_params.get("status")
        if status_param:
            queryset = queryset.filter(status__iexact=status_param.strip())

        # Filter: Course ID
        course_param = request.query_params.get("course_id") or request.query_params.get("course")
        if course_param and str(course_param).isdigit():
            queryset = queryset.filter(course_id=int(course_param))

        # Filter: Category ID
        category_param = request.query_params.get("category_id") or request.query_params.get("category")
        if category_param and str(category_param).isdigit():
            queryset = queryset.filter(course__subcategory__category_id=int(category_param))

        # Filter: Subcategory ID
        subcategory_param = request.query_params.get("subcategory_id") or request.query_params.get("subcategory")
        if subcategory_param and str(subcategory_param).isdigit():
            queryset = queryset.filter(course__subcategory_id=int(subcategory_param))

        # Filter: Date (single date or range)
        date_param = (
            request.query_params.get("date")
            or request.query_params.get("select_date")
            or request.query_params.get("selected_date")
        )
        if date_param:
            try:
                date_clean = date_param.strip().split("T")[0]
                parsed = parse_date(date_clean)
                if parsed:
                    queryset = queryset.filter(granted_at__date=parsed)
            except Exception:
                pass
        else:
            date_from = request.query_params.get("date_from") or request.query_params.get("start_date")
            if date_from:
                try:
                    p_from = parse_date(date_from.strip().split("T")[0])
                    if p_from:
                        queryset = queryset.filter(granted_at__date__gte=p_from)
                except Exception:
                    pass
            date_to = request.query_params.get("date_to") or request.query_params.get("end_date")
            if date_to:
                try:
                    p_to = parse_date(date_to.strip().split("T")[0])
                    if p_to:
                        queryset = queryset.filter(granted_at__date__lte=p_to)
                except Exception:
                    pass

        enrollment_id = request.query_params.get("id") or request.query_params.get("enrollment_id")
        if enrollment_id and str(enrollment_id).isdigit():
            queryset = queryset.filter(id=int(enrollment_id))

        user_id = request.query_params.get("user_id")
        if user_id and str(user_id).isdigit():
            queryset = queryset.filter(user_id=int(user_id))

        # Search: Student ID, Student name, email, phone number, or course name
        search_query = request.query_params.get("search") or request.query_params.get("q")
        if search_query:
            q_clean = search_query.strip()
            search_q = (
                Q(user__email__icontains=q_clean)
                | Q(user__phone_number__icontains=q_clean)
                | Q(user__student_profile__full_name__icontains=q_clean)
                | Q(course__name__icontains=q_clean)
            )
            if q_clean.isdigit():
                q_id = int(q_clean)
                search_q |= Q(id=q_id) | Q(user_id=q_id) | Q(course_id=q_id)
            queryset = queryset.filter(search_q)

        items, pagination = _paginate(request, queryset, default_limit=15)
        return api_response(
            message="Course enrollments retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=AdminManualEnrollmentSerializer(items, many=True, context={"request": request}).data,
            pagination=pagination,
        )

    def post(self, request):
        if not has_custom_permission(request.user, "enrollment.edit"):
            return api_error(
                message="Permission denied. 'enrollment.edit' required.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = AdminCreateManualEnrollmentSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return api_error(
                message="Invalid enrollment data.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        enrollment = serializer.save()
        return api_response(
            message="Manual enrollment created successfully.",
            status_code=status.HTTP_201_CREATED,
            data=AdminManualEnrollmentSerializer(enrollment, context={"request": request}).data,
        )


class AdminEnrollmentStatsView(APIView):
    """
    KPI summary statistics for Operations -> Enrollments header cards:
    - Total Enrollments
    - Pending Enrollments
    - Active Enrollments
    - Revoked Enrollments
    Matches Figma:
    - OPERATIONS -> Enrollments (#1027:8979)
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("enrollment.view")]

    def get(self, request):
        # now = timezone.now()
        # first_day_current_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        # first_day_prev_month = (first_day_current_month - timedelta(days=1)).replace(day=1)

        total_all = CourseEnrollment.objects.count()
        pending_all = CourseEnrollment.objects.filter(status=EnrollmentStatus.PENDING).count()
        active_all = CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE).count()
        revoked_all = CourseEnrollment.objects.filter(status=EnrollmentStatus.REVOKED).count()

        # Monthly counts for trend calculation
        # total_curr = CourseEnrollment.objects.filter(granted_at__gte=first_day_current_month).count()
        # total_prev = CourseEnrollment.objects.filter(granted_at__gte=first_day_prev_month, granted_at__lt=first_day_current_month).count()

        # pending_curr = CourseEnrollment.objects.filter(status=EnrollmentStatus.PENDING, granted_at__gte=first_day_current_month).count()
        # pending_prev = CourseEnrollment.objects.filter(status=EnrollmentStatus.PENDING, granted_at__gte=first_day_prev_month, granted_at__lt=first_day_current_month).count()

        # active_curr = CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE, granted_at__gte=first_day_current_month).count()
        # active_prev = CourseEnrollment.objects.filter(status=EnrollmentStatus.ACTIVE, granted_at__gte=first_day_prev_month, granted_at__lt=first_day_current_month).count()

        # revoked_curr = CourseEnrollment.objects.filter(status=EnrollmentStatus.REVOKED, granted_at__gte=first_day_current_month).count()
        # revoked_prev = CourseEnrollment.objects.filter(status=EnrollmentStatus.REVOKED, granted_at__gte=first_day_prev_month, granted_at__lt=first_day_current_month).count()

        stats_data = {
            "total_enrollments": {
                "count": total_all,
                # "trend": _calculate_trend(total_curr, total_prev),
                # "label": "from last month",
            },
            "pending_enrollments": {
                "count": pending_all,
                # "trend": _calculate_trend(pending_curr, pending_prev),
                # "label": "from last month",
            },
            "active_enrollments": {
                "count": active_all,
                # "trend": _calculate_trend(active_curr, active_prev),
                # "label": "from last month",
            },
            "revoked_enrollments": {
                "count": revoked_all,
                # "trend": _calculate_trend(revoked_curr, revoked_prev),
                # "label": "from last month",
            },
        }

        return api_response(
            message="Enrollment statistics retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=stats_data,
        )


class AdminEnrollmentDetailActionView(APIView):
    """
    Retrieve single enrollment details (GET) or update status (PATCH/POST).
    Matches Figma:
    - OPERATIONS -> Enrollments (#1027:8979) table actions
    """
    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated(), HasCustomPermission("enrollment.view")]
        return [IsAuthenticated(), HasCustomPermission("enrollment.edit")]

    def get(self, request, pk):
        enrollment = get_object_or_404(
            CourseEnrollment.objects.select_related(
                "user",
                "user__student_profile",
                "course",
                "course__subcategory__category",
                "granted_by",
            ),
            pk=pk,
        )
        return api_response(
            message="Enrollment details retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=AdminManualEnrollmentSerializer(enrollment, context={"request": request}).data,
        )

    def patch(self, request, pk):
        enrollment = get_object_or_404(CourseEnrollment, pk=pk)
        new_status = request.data.get("status")
        if not new_status or new_status.lower() not in (
            EnrollmentStatus.ACTIVE,
            EnrollmentStatus.PENDING,
            EnrollmentStatus.REVOKED,
        ):
            return api_error(
                message=f"Invalid status. Must be one of: active, pending, revoked.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        enrollment.status = new_status.lower()
        enrollment.save(update_fields=["status", "updated_at"])

        return api_response(
            message=f"Enrollment status updated to '{enrollment.status}'.",
            status_code=status.HTTP_200_OK,
            data=AdminManualEnrollmentSerializer(enrollment, context={"request": request}).data,
        )

    def delete(self, request, pk):
        enrollment = get_object_or_404(CourseEnrollment, pk=pk)
        enrollment.delete()
        return api_response(
            message="Enrollment deleted successfully.",
            status_code=status.HTTP_200_OK,
        )


class AdminEnrollmentActivateView(APIView):
    """
    Direct Activate endpoint: POST /api/operations/enrollments/<id>/activate/
    Matches Figma Enrollments table 'ACtive' button action.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("enrollment.edit")]

    def post(self, request, pk):
        enrollment = get_object_or_404(CourseEnrollment, pk=pk)
        enrollment.status = EnrollmentStatus.ACTIVE
        enrollment.save(update_fields=["status", "updated_at"])
        return api_response(
            message="Enrollment activated successfully.",
            status_code=status.HTTP_200_OK,
            data=AdminManualEnrollmentSerializer(enrollment, context={"request": request}).data,
        )


class AdminEnrollmentRevokeView(APIView):
    """
    Direct Revoke endpoint: POST /api/operations/enrollments/<id>/revoke/
    Matches Figma Enrollments table 'REvoke' button action.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("enrollment.edit")]

    def post(self, request, pk):
        enrollment = get_object_or_404(CourseEnrollment, pk=pk)
        enrollment.status = EnrollmentStatus.REVOKED
        enrollment.save(update_fields=["status", "updated_at"])
        return api_response(
            message="Enrollment revoked successfully.",
            status_code=status.HTTP_200_OK,
            data=AdminManualEnrollmentSerializer(enrollment, context={"request": request}).data,
        )


# ==============================================================================
# LOOKUP VIEWS (Figma: Seaching Student, selected Student, course selected)
# ==============================================================================

class AdminStudentSearchListView(APIView):
    """
    GET: Search students for manual enrollment modal (showing top 5 or custom limit).
    Matches Figma:
    - Seaching Student (#1027:6493)
    - selected Student (#1027:6942)
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("enrollment.view")]

    def get(self, request):
        search = (
            request.query_params.get("search")
            or request.query_params.get("q")
            or ""
        ).strip()
        try:
            limit = min(int(request.query_params.get("limit", 5)), 20)
        except (ValueError, TypeError):
            limit = 5

        queryset = (
            User.objects.filter(role=UserRole.STUDENT, is_active=True)
            .select_related("student_profile")
            .order_by("email")
        )
        # Added student ID search functionality
        if search:
            id_filter = Q(id=int(search)) if search.isdigit() else Q()
            queryset = queryset.filter(
                Q(email__icontains=search)
                | Q(phone_number__icontains=search)
                | Q(student_profile__full_name__icontains=search)
                | Q(student_profile__student_institution__icontains=search)
                | id_filter
            )

        items = list(queryset[:limit])
        serializer = AdminStudentSearchSerializer(items, many=True, context={"request": request})

        return api_response(
            message="Student search results retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=serializer.data,
            count=len(items),
        )




# ==============================================================================
# APPROVALS VIEWS (Figma: OPERATIONS -> Approvals #1066:14513 & #1066:15674)
# Review Approval (#1066:16281), View Approval (#1066:16772), Reject Approval (#1066:17263)
# ==============================================================================

class AdminApprovalListView(APIView):
    """
    List approval requests with comprehensive filtering.
    Matches Figma: OPERATIONS -> Approvals table.
    Filters: course, category, status, date, type, search.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = ApprovalRequest.objects.select_related("submitted_by", "reviewer", "reviewed_by").order_by("-submitted_at")

        # Role-based visibility:
        # Teachers/Managers see what they submitted or are assigned to review.
        # Staff/Admins see platform-wide requests.
        user = request.user
        if not (user.is_staff or user.is_superuser or getattr(user, "role", "") in ["admin", "super_admin"]):
            queryset = queryset.filter(Q(submitted_by=user) | Q(reviewer=user))

        # 1. Course Filter
        course = request.query_params.get("course")
        if course:
            queryset = queryset.filter(course_name__icontains=course.strip())

        # 2. Category Filter
        category = request.query_params.get("category")
        if category:
            queryset = queryset.filter(category_name__icontains=category.strip())

        # 3. Status Filter (Pending, Approved, Rejected)
        status_param = request.query_params.get("status")
        if status_param and status_param.lower() != "all":
            queryset = queryset.filter(status__iexact=status_param.strip())

        # 4. Type Filter (Module, Lesson, MCQ, CQ, Video, Course, Profile)
        type_param = request.query_params.get("type")
        if type_param and type_param.lower() != "all":
            queryset = queryset.filter(request_type__iexact=type_param.strip())

        # 5. Date / Date Range Filter
        date_param = request.query_params.get("date")
        if date_param:
            queryset = queryset.filter(submitted_at__date=date_param)

        date_from = request.query_params.get("date_from")
        if date_from:
            queryset = queryset.filter(submitted_at__date__gte=date_from)

        date_to = request.query_params.get("date_to")
        if date_to:
            queryset = queryset.filter(submitted_at__date__lte=date_to)

        review_id = (
            request.query_params.get("id")
            or request.query_params.get("approval_id")
            or request.query_params.get("review_id")
        )
        if review_id and str(review_id).isdigit():
            queryset = queryset.filter(id=int(review_id))

        # 6. Global Search (by name, email, phone, title, ID)
        search = request.query_params.get("search")
        if search:
            search = search.strip()
            search_q = (
                Q(title__icontains=search)
                | Q(subtitle__icontains=search)
                | Q(course_name__icontains=search)
                | Q(category_name__icontains=search)
                | Q(submitted_by__email__icontains=search)
                | Q(submitted_by__phone_number__icontains=search)
                | Q(submitted_by__student_profile__full_name__icontains=search)
                | Q(submitted_by__teacher_profile__full_name__icontains=search)
                | Q(reviewer__email__icontains=search)
            )
            if search.isdigit():
                s_id = int(search)
                search_q |= Q(id=s_id) | Q(submitted_by_id=s_id) | Q(reviewer_id=s_id)
            queryset = queryset.filter(search_q)

        items, pagination = _paginate(request, queryset, default_limit=15)
        serializer = ApprovalRequestListSerializer(items, many=True, context={"request": request})

        return api_response(
            message="Approval requests retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=serializer.data,
            pagination=pagination,
        )


class AdminApprovalStatsView(APIView):
    """
    Summary stats for Approvals page.
    Matches Figma 3 KPI Cards (#1066:14760 / #1066:15928):
      1. Pending Approvals (Awaiting your response)
      2. Approved Approvals (Successfully approved requests)
      3. Rejected Approvals (Requests that were declined)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        queryset = ApprovalRequest.objects.all()
        if not (user.is_staff or user.is_superuser or getattr(user, "role", "") in ["admin", "super_admin"]):
            queryset = queryset.filter(Q(submitted_by=user) | Q(reviewer=user))

        pending_count = queryset.filter(status=ApprovalRequest.ApprovalStatus.PENDING).count()
        approved_count = queryset.filter(status=ApprovalRequest.ApprovalStatus.APPROVED).count()
        rejected_count = queryset.filter(status=ApprovalRequest.ApprovalStatus.REJECTED).count()

        data = {
            "pending_approvals": {
                "value": pending_count,
                # "label": "Pending Approvals",
                # "subtext": "Awaiting your response.",
            },
            "approved_approvals": {
                "value": approved_count,
                # "label": "Approved Approvals",
                # "subtext": "Successfully approved requests.",
            },
            "rejected_approvals": {
                "value": rejected_count,
                # "label": "Rejected Approvals",
                # "subtext": "Requests that were declined.",
            },
        }

        return api_response(
            message="Approval statistics retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=data,
        )


class AdminApprovalDetailView(APIView):
    """
    Detailed approval item view.
    Supplies polymorphic content_payload for 'Review Approval' modal (#1066:16281)
    and review feedback for 'View Approval' modal (#1066:16772).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        approval = get_object_or_404(
            ApprovalRequest.objects.select_related("submitted_by", "reviewer", "reviewed_by"),
            pk=pk,
        )
        serializer = ApprovalRequestDetailSerializer(approval, context={"request": request})

        return api_response(
            message="Approval request details retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=serializer.data,
        )


class AdminApprovalActionView(APIView):
    """
    Unified decision endpoint: handles both 'approve' and 'reject' actions.
    Approve -> Marks approved, timestamps, and logs activity.
    Reject -> Validates rejection reason, stores feedback, and logs activity.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        approval = get_object_or_404(ApprovalRequest, pk=pk)

        serializer = ApprovalReviewActionSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(
                message="Invalid action payload.",
                status_code=status.HTTP_400_BAD_REQUEST,
                errors=serializer.errors,
            )

        action = serializer.validated_data["action"]
        now = timezone.now()

        if action == "approve":
            approval.status = ApprovalRequest.ApprovalStatus.APPROVED
            approval.rejection_reason = ""
            approval.reviewed_at = now
            approval.reviewed_by = request.user
            approval.save()

            # Record in ActivityLog (apps.monitor)
            log_activity(
                request=request,
                actor=request.user,
                category="content",
                title=f"Approved {approval.get_request_type_display()}: {approval.title}",
                subtitle=approval.subtitle or approval.course_name,
                action="approval.approved",
                resource="Approvals",
                description=f"{request.user.get_full_name() or request.user.email} approved {approval.request_type} request #{approval.id}",
                details={"approval_id": approval.id, "type": approval.request_type, "title": approval.title},
            )

            msg = f"{approval.get_request_type_display()} '{approval.title}' has been successfully approved."
        else:
            reason = serializer.validated_data.get("rejection_reason", "").strip()
            approval.status = ApprovalRequest.ApprovalStatus.REJECTED
            approval.rejection_reason = reason
            approval.reviewed_at = now
            approval.reviewed_by = request.user
            approval.save()

            # Record in ActivityLog (apps.monitor)
            log_activity(
                request=request,
                actor=request.user,
                category="content",
                title=f"Rejected {approval.get_request_type_display()}: {approval.title}",
                subtitle=f"Reason: {reason[:60]}...",
                action="approval.rejected",
                resource="Approvals",
                description=f"{request.user.get_full_name() or request.user.email} rejected {approval.request_type} request #{approval.id}",
                details={"approval_id": approval.id, "type": approval.request_type, "rejection_reason": reason},
            )

            msg = f"{approval.get_request_type_display()} '{approval.title}' has been rejected."

        return api_response(
            message=msg,
            status_code=status.HTTP_200_OK,
            data=ApprovalRequestDetailSerializer(approval, context={"request": request}).data,
        )


class AdminApprovalApproveView(APIView):
    """Dedicated endpoint to approve an approval request."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        return AdminApprovalActionView().post(request, pk)


class AdminApprovalRejectView(APIView):
    """Dedicated endpoint to reject an approval request with rejection reason."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        data = request.data.copy()
        data["action"] = "reject"
        request._full_data = data
        return AdminApprovalActionView().post(request, pk)
