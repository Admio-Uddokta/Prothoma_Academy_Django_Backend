from datetime import timedelta
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.authentication.utils.common import api_error, api_response
from apps.payments.models import (
    CourseEnrollment,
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

        # Filter: Date range
        date_from = request.query_params.get("date_from")
        if date_from:
            queryset = queryset.filter(submitted_at__date__gte=date_from)
        date_to = request.query_params.get("date_to")
        if date_to:
            queryset = queryset.filter(submitted_at__date__lte=date_to)

        # Search: Name, Email, Phone number, Transaction ID, Sender phone
        search_query = request.query_params.get("search") or request.query_params.get("q")
        if search_query:
            q_clean = search_query.strip()
            queryset = queryset.filter(
                Q(user__email__icontains=q_clean)
                | Q(user__phone_number__icontains=q_clean)
                | Q(user__student_profile__full_name__icontains=q_clean)
                | Q(user__teacher_profile__full_name__icontains=q_clean)
                | Q(transaction_id__icontains=q_clean)
                | Q(bkash_phone_number__icontains=q_clean)
            )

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
    GET: List active/revoked course enrollments.
    POST: Create manual enrollment for a student.
    Matches Figma: OPERATIONS -> Enrollments.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("enrollment.view")]

    def get(self, request):
        queryset = (
            CourseEnrollment.objects
            .select_related("user", "course", "granted_by")
            .order_by("-granted_at")
        )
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
