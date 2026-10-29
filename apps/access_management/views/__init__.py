# Re-export views split according to architectural domains (Image / Figma layout):
# 1. MONITOR -> Activity Log
from apps.monitor.views import (
    AdminActivityLogListView,
)

# 2. OPERATIONS -> Payments, Approvals, Enrollments
from apps.operations.views import (
    AdminPaymentApprovalListView,
    AdminPaymentApprovalActionView,
    AdminManualEnrollmentListView,
)

# 3. ACCESS MANAGEMENT -> Permissions, Users, Lookups, Device Sessions, OTPs, Managers, Navigation
from apps.access_management.views.permissions import (
    SystemPermissionListView,
    RoleDefaultPermissionsView,
    UserPermissionMatrixView,
)
from apps.access_management.views.users import (
    AdminUserStatsView,
    AdminUserManagementListView,
    AdminUserManagementDetailView,
)
from apps.access_management.views.lookups import (
    AdminInstitutionListView,
    AdminLevelListView,
    AdminGroupListView,
    AdminTeacherSearchListView,
)
from apps.access_management.views.device_sessions_otps import (
    AdminDeviceSessionListView,
    AdminDeviceSessionDetailView,
    AdminDeviceSessionRevokeView,
    AdminOTPListView,
)
from apps.access_management.views.navigation import (
    AdminNavigationMenuView,
)
from apps.access_management.views.teacher_managers import (
    TeacherManagerListCreateView,
    TeacherManagerDetailView,
    TeacherManagerMatrixTemplateView,
)
from apps.access_management.services import (
    get_target_teacher as _get_target_teacher,
    apply_manager_permissions as _apply_manager_permissions,
)

__all__ = [
    # Monitor
    "AdminActivityLogListView",
    # Operations
    "AdminPaymentApprovalListView",
    "AdminPaymentApprovalActionView",
    "AdminManualEnrollmentListView",
    # Roles & Permissions
    "SystemPermissionListView",
    "RoleDefaultPermissionsView",
    "UserPermissionMatrixView",
    # User Management
    "AdminUserStatsView",
    "AdminUserManagementListView",
    "AdminUserManagementDetailView",
    # Lookups
    "AdminInstitutionListView",
    "AdminLevelListView",
    "AdminGroupListView",
    "AdminTeacherSearchListView",
    # Device Sessions & OTPs
    "AdminDeviceSessionListView",
    "AdminDeviceSessionDetailView",
    "AdminDeviceSessionRevokeView",
    "AdminOTPListView",
    # Navigation
    "AdminNavigationMenuView",
    # Teacher Managers
    "TeacherManagerListCreateView",
    "TeacherManagerDetailView",
    "TeacherManagerMatrixTemplateView",
    # Service Helpers
    "_get_target_teacher",
    "_apply_manager_permissions",
]
