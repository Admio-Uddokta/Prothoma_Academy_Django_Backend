from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.models import OTP
from apps.student_dashboard.models import StudentDeviceSession
from apps.access_management.permissions import HasCustomPermission
from apps.access_management.utils import log_admin_activity
from apps.access_management.serializers import (
    AdminDeviceSessionSerializer,
    AdminOTPLogSerializer,
)
from apps.access_management.common import _paginate


class AdminDeviceSessionListView(APIView):
    """List student active device sessions."""
    permission_classes = [IsAuthenticated, HasCustomPermission("device_session.view")]

    def get(self, request):
        queryset = StudentDeviceSession.objects.select_related("user").order_by("-last_active")
        user_id = request.query_params.get("user_id")
        if user_id:
            queryset = queryset.filter(user_id=user_id)

        items, pagination = _paginate(request, queryset, default_limit=15)
        return Response({
            "data": AdminDeviceSessionSerializer(items, many=True).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)


class AdminDeviceSessionRevokeView(APIView):
    """Force terminate/revoke student device session."""
    permission_classes = [IsAuthenticated, HasCustomPermission("device_session.delete")]

    def delete(self, request, pk):
        session = get_object_or_404(StudentDeviceSession, pk=pk)
        user_info = f"{session.user.get_full_name() or session.user.email}"
        session.delete()

        log_admin_activity(
            request=request,
            action="device_session.revoked",
            resource="Device Sessions",
            description=f"Revoked active device session for user '{user_info}'.",
            details={"session_id": pk},
        )
        return Response({"message": "Device session revoked successfully."}, status=status.HTTP_200_OK)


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
            "data": AdminOTPLogSerializer(items, many=True).data,
            "pagination": pagination,
        }, status=status.HTTP_200_OK)

