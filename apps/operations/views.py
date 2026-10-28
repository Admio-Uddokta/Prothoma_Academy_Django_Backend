from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.payments.models import (
    CourseEnrollment,
    PaymentSubmission,
)
from apps.access_management.permissions import (
    HasCustomPermission,
    has_custom_permission,
)
from apps.access_management.serializers import (
    AdminPaymentSubmissionSerializer,
    AdminPaymentReviewActionSerializer,
    AdminManualEnrollmentSerializer,
    AdminCreateManualEnrollmentSerializer,
)
from apps.access_management.common import _paginate


# ==============================================================================
# PAYMENTS & APPROVALS VIEWS (Figma: OPERATIONS -> Payments / Approvals)
# ==============================================================================

class AdminPaymentApprovalListView(APIView):
    """
    List payment submissions for review (Pending, Approved, Rejected).
    Matches Figma: OPERATIONS -> Payments.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("payment.view")]

    def get(self, request):
        queryset = PaymentSubmission.objects.select_related("user", "course", "reviewed_by").order_by("-submitted_at")
        submission_status = request.query_params.get("status")
        if submission_status:
            queryset = queryset.filter(status=submission_status)

        items, pagination = _paginate(request, queryset, default_limit=15)
        return Response({
            "data": AdminPaymentSubmissionSerializer(items, many=True, context={"request": request}).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)


class AdminPaymentApprovalActionView(APIView):
    """
    Review and Approve/Reject payment submission.
    Matches Figma: OPERATIONS -> Approvals.
    """
    permission_classes = [IsAuthenticated, HasCustomPermission("payment.edit")]

    def post(self, request, pk):
        submission = get_object_or_404(PaymentSubmission, pk=pk)
        serializer = AdminPaymentReviewActionSerializer(
            data=request.data,
            context={"request": request, "submission": submission},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        submission, msg = serializer.save()
        return Response({
            "message": msg,
            "data": AdminPaymentSubmissionSerializer(submission, context={"request": request}).data,
        }, status=status.HTTP_200_OK)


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
        queryset = CourseEnrollment.objects.select_related("user", "course").order_by("-granted_at")
        items, pagination = _paginate(request, queryset, default_limit=15)
        return Response({
            "data": AdminManualEnrollmentSerializer(items, many=True).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        if not has_custom_permission(request.user, "enrollment.edit"):
            return Response({"message": "Permission denied. 'enrollment.edit' required."}, status=status.HTTP_403_FORBIDDEN)

        serializer = AdminCreateManualEnrollmentSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        enrollment = serializer.save()
        return Response({
            "message": "Manual enrollment created successfully.",
            "data": AdminManualEnrollmentSerializer(enrollment).data,
        }, status=status.HTTP_201_CREATED)
