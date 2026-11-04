from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.authentication.models import OTP
from apps.student_dashboard.models import StudentDeviceSession
from apps.access_management.permissions import HasCustomPermission
from apps.monitor.utils import log_admin_activity
from apps.access_management.serializers import (
    AdminDeviceSessionListSerializer,
    AdminDeviceSessionDetailSerializer,
    AdminDeviceSessionSerializer,
    AdminOTPLogSerializer,
)
from apps.access_management.common import _paginate
from apps.authentication.utils.common import api_response, api_error



class AdminDeviceSessionListView(APIView):
    """List student device sessions with search and date range filtering."""
    permission_classes = [IsAuthenticated, HasCustomPermission("device_session.view")]

    def get(self, request):
        queryset = (
            StudentDeviceSession.objects.select_related("user", "user__student_profile")
            .order_by("-last_seen")
        )

        # 1. Search Filter (User ID, Session ID, full name, email, phone, IP, device name)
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

        # 2. Date Range Filter (start_date, end_date)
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

        # 3. Optional is_active filter (all / active / inactive)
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
        return api_response(
            message="Device sessions retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=AdminDeviceSessionListSerializer(items, many=True, context={"request": request}).data,
            pagination=pagination,
        )


class AdminDeviceSessionDetailView(APIView):
    """View full session details or revoke student device session."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        """Retrieve complete session details (all security and technical fields)."""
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
        """Force terminate/revoke student device session."""
        session = get_object_or_404(
            StudentDeviceSession.objects.select_related("user", "user__student_profile"), 
            pk=pk
        )
        user_info = f"{session.user.get_full_name() or session.user.email}"

        # Blacklist refresh token if outstanding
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


# Backward-compatible alias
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
        return api_response(
            message="OTP list retrieved successfully.",
            status_code=status.HTTP_200_OK,
            data=AdminOTPLogSerializer(items, many=True, context={"request": request}).data,
            pagination=pagination,
        )
