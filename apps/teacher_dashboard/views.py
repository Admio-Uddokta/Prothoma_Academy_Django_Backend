from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access_management.permissions import HasCustomPermission
from apps.authentication.models import UserRole
from apps.teacher_dashboard.services import (
    build_header,
    build_row_1_financial,
    build_row_2_academic,
    build_row_3_operations,
    build_row_4_performance,
    build_summary,
)

DASHBOARD_ROLES = {
    UserRole.TEACHER,
    UserRole.MANAGER,
    UserRole.ADMIN,
    UserRole.SUPER_ADMIN,
}


def _check_dashboard_permission(user):
    """Return None if the user may access the dashboard, else a 403 Response."""
    if user.is_staff or user.is_superuser or getattr(user, "role", "") in DASHBOARD_ROLES:
        return None
    return Response(
        {"message": "Permission denied. Staff, Admin or Teacher access required."},
        status=status.HTTP_403_FORBIDDEN,
    )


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
    """Row 1 — Financial Overview (includes header + yearly earnings statistics)."""

    permission_classes = [IsAuthenticated, HasCustomPermission("analytics.view")]
    success_message = "Teacher dashboard financial data retrieved successfully."

    def build_data(self, request, now):
        return {
            "header": build_header(request.user, request),
            "row_1_financial": build_row_1_financial(request, now),
        }


class AdminDashboardAcademicView(AdminDashboardBaseView):
    """Row 2 — Academic & Demographic Overview (?year=)."""

    success_message = "Teacher dashboard academic data retrieved successfully."

    def build_data(self, request, now):
        return {"row_2_academic": build_row_2_academic(request, now)}


class AdminDashboardOperationsView(AdminDashboardBaseView):
    """Row 3 — Operational Tasks & Live Activity (?year=&month=)."""

    success_message = "Teacher dashboard operations data retrieved successfully."

    def build_data(self, request, now):
        return {"row_3_operations": build_row_3_operations(request, now)}


class AdminDashboardPerformanceView(AdminDashboardBaseView):
    """Row 4 — Performance, Leaderboard, Platform Insights & Summary."""

    success_message = "Teacher dashboard performance data retrieved successfully."

    def build_data(self, request, now):
        return {
            "row_4_performance": build_row_4_performance(request, now),
            "summary": build_summary(),
        }
