from datetime import timedelta
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.common import _paginate
from apps.access_management.permissions import HasCustomPermission, has_custom_permission
from apps.access_management.permissions import is_super_admin
from apps.access_management.approval_views import apply_approval_request
from apps.authentication.models import OTP, User, UserRole
from apps.authentication.utils.common import api_error, api_response
from apps.courses.models import Course
from apps.monitor.utils import log_activity, log_admin_activity
from apps.operations.models import ApprovalRequest
from apps.operations.serializers import (
    ApprovalRequestDetailSerializer,
    ApprovalRequestListSerializer,
    ApprovalReviewActionSerializer,
    AdminDeviceSessionListSerializer,
    AdminDeviceSessionDetailSerializer,
    AdminOTPLogSerializer,
)
from apps.student_dashboard.models import StudentDeviceSession
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from apps.payments.views.teacher import (
    AdminEnrollmentActivateView,
    AdminEnrollmentDetailActionView,
    AdminEnrollmentRevokeView,
    AdminEnrollmentStatsView,
    AdminManualEnrollmentListView,
    AdminPaymentApprovalActionView,
    AdminPaymentApprovalListView,
    AdminPaymentApproveView,
    AdminPaymentRejectView,
    AdminPaymentStatsView,
    AdminStudentSearchListView,
)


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

        return Response({
            "success": True,
            "message": "Approval requests retrieved successfully.",
            "data": serializer.data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)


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

        has_staged_change = bool((approval.content_payload or {}).get("workflow_action"))
        if has_staged_change and not is_super_admin(request.user):
            return api_error("Only Prothoma super admins can approve or reject this request.", status.HTTP_403_FORBIDDEN)
        if approval.status != ApprovalRequest.ApprovalStatus.PENDING:
            return api_error("This approval request has already been reviewed.", status.HTTP_409_CONFLICT)

        if action == "approve":
            if has_staged_change:
                try:
                    apply_approval_request(approval, request)
                except Exception as exc:
                    return api_error(
                        message="Could not apply the requested change.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                        errors=getattr(exc, "detail", str(exc)),
                    )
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


# ==============================================================================
# Operations Views: Device Sessions & OTPs
# ==============================================================================


class AdminDeviceSessionListView(APIView):
    """List student device sessions with search and date range filtering."""
    permission_classes = [IsAuthenticated, HasCustomPermission("device_session.view")]

    def get(self, request):
        queryset = (
            StudentDeviceSession.objects.select_related("user", "user__student_profile")
            .order_by("-last_seen")
        )

        search = request.query_params.get("search", "").strip()
        if search:
            search_query = (
                Q(user__student_profile__full_name__icontains=search) |
                Q(user__email__icontains=search) |
                Q(user__phone_number__icontains=search) |
                Q(device_name__icontains=search) |
                Q(ip_address__icontains=search)
            )
            if search.isdigit():
                search_query |= Q(user_id=int(search)) | Q(id=int(search))
            queryset = queryset.filter(search_query)

        start_date = request.query_params.get("start_date")
        end_date = request.query_params.get("end_date")
        if start_date:
            parsed_start = parse_date(start_date)
            if parsed_start:
                queryset = queryset.filter(created_at__date__gte=parsed_start)
        if end_date:
            parsed_end = parse_date(end_date)
            if parsed_end:
                queryset = queryset.filter(created_at__date__lte=parsed_end)

        is_active = request.query_params.get("is_active")
        if is_active is not None and is_active != "":
            if is_active.lower() in ["true", "1"]:
                queryset = queryset.filter(is_active=True)
            elif is_active.lower() in ["false", "0"]:
                queryset = queryset.filter(is_active=False)

        session_id = request.query_params.get("id") or request.query_params.get("session_id")
        if session_id and str(session_id).isdigit():
            queryset = queryset.filter(id=int(session_id))

        user_id = request.query_params.get("user_id")
        if user_id and str(user_id).isdigit():
            queryset = queryset.filter(user_id=int(user_id))

        items, pagination = _paginate(request, queryset, default_limit=15)
        return Response({
            "success": True,
            "message": "Device sessions retrieved successfully.",
            "data": AdminDeviceSessionListSerializer(items, many=True, context={"request": request}).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)


class AdminDeviceSessionDetailView(APIView):
    """View full session details or revoke student device session."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        session = get_object_or_404(
            StudentDeviceSession.objects.select_related("user", "user__student_profile"), 
            pk=pk
        )
        return api_response(
            message="Device session details retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=AdminDeviceSessionDetailSerializer(session, context={"request": request}).data,
        )

    def delete(self, request, pk):
        session = get_object_or_404(
            StudentDeviceSession.objects.select_related("user", "user__student_profile"), 
            pk=pk
        )
        user_info = f"{session.user.get_full_name() or session.user.email}"

        try:
            outstanding = OutstandingToken.objects.filter(token=session.jti).first()
            if outstanding:
                BlacklistedToken.objects.get_or_create(token=outstanding)
        except Exception:
            pass

        session.is_active = False
        session.revoked_at = timezone.now()
        session.revoked_reason = "admin_revoked"
        session.save(update_fields=["is_active", "revoked_at", "revoked_reason"])

        log_admin_activity(
            request=request,
            action="device_session.revoked",
            resource="Device Sessions",
            description=f"Revoked device session for user '{user_info}'.",
            details={"session_id": pk, "device": session.device_name},
        )
        return api_response(
            message="Device session revoked successfully.",
            status_code=status.HTTP_200_OK,
        )


AdminDeviceSessionRevokeView = AdminDeviceSessionDetailView


class AdminOTPListView(APIView):
    """View OTP requests and verification history."""
    permission_classes = [IsAuthenticated, HasCustomPermission("otp.view")]

    def get(self, request):
        queryset = OTP.objects.select_related("user").order_by("-created_at")
        channel = request.query_params.get("channel")
        if channel:
            queryset = queryset.filter(channel=channel)

        items, pagination = _paginate(request, queryset, default_limit=15)
        return Response({
            "success": True,
            "message": "OTP list retrieved successfully.",
            "data": AdminOTPLogSerializer(items, many=True, context={"request": request}).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)
