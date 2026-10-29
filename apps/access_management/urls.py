from django.urls import path
from apps.access_management.views import (
    AdminActivityLogListView,
    AdminDeviceSessionListView,
    AdminDeviceSessionDetailView,
    AdminDeviceSessionRevokeView,
    AdminManualEnrollmentListView,
    AdminOTPListView,
    AdminPaymentApprovalActionView,
    AdminPaymentApprovalListView,
    AdminUserManagementDetailView,
    AdminUserManagementListView,
    AdminUserStatsView,
    SystemPermissionListView,
    RoleDefaultPermissionsView,
    UserPermissionMatrixView,
    AdminNavigationMenuView,
    AdminInstitutionListView,
    AdminLevelListView,
    AdminGroupListView,
    AdminTeacherSearchListView,
    TeacherManagerListCreateView,
    TeacherManagerDetailView,
    TeacherManagerMatrixTemplateView,
)

app_name = "access_management"

urlpatterns = [
    # 1. Roles & Permissions (Matrix)
    path("permissions/", SystemPermissionListView.as_view(), name="system_permissions_list"),
    path("roles/", RoleDefaultPermissionsView.as_view(), name="role_default_permissions_list"),
    path("roles/<str:role_name>/", RoleDefaultPermissionsView.as_view(), name="role_default_permissions_detail"),
    path("users/<int:user_id>/permission-matrix/", UserPermissionMatrixView.as_view(), name="user_permission_matrix"),

    # 2. Activity Logs
    path("activity-logs/", AdminActivityLogListView.as_view(), name="admin_activity_logs"),

    # 3. User Management
    path("users/", AdminUserManagementListView.as_view(), name="admin_users_list_create"),
    path("users/stats/", AdminUserStatsView.as_view(), name="admin_users_stats"),
    path("users/institution-list/", AdminInstitutionListView.as_view(), name="admin_institution_list"),
    path("users/level-list/", AdminLevelListView.as_view(), name="admin_level_list"),
    path("users/group-list/", AdminGroupListView.as_view(), name="admin_group_list"),
    path("users/teachers-search/", AdminTeacherSearchListView.as_view(), name="admin_teachers_search"),
    path("teachers/search/", AdminTeacherSearchListView.as_view(), name="admin_teachers_search_alias"),
    path("users/<int:pk>/", AdminUserManagementDetailView.as_view(), name="admin_user_detail_update_delete"),

    # 3.1. Teacher Perspective: Manager Management (Figma #960:15709 & #960:19720)
    path("access-management/teacher-managers/", TeacherManagerListCreateView.as_view(), name="teacher_managers_list_create"),
    path("access-management/teacher-managers/matrix-template/", TeacherManagerMatrixTemplateView.as_view(), name="teacher_managers_matrix_template"),
    path("access-management/teacher-managers/<int:pk>/", TeacherManagerDetailView.as_view(), name="teacher_managers_detail_update_delete"),

    # 4. Device Sessions & OTPs
    path("device-sessions/", AdminDeviceSessionListView.as_view(), name="admin_device_sessions"),
    path("device-sessions/<int:pk>/", AdminDeviceSessionDetailView.as_view(), name="admin_device_session_detail"),
    path("otps/", AdminOTPListView.as_view(), name="admin_otps"),

    # 5. Payments & Approvals
    path("payments/", AdminPaymentApprovalListView.as_view(), name="admin_payments_list"),
    path("payments/<int:pk>/", AdminPaymentApprovalActionView.as_view(), name="admin_payment_action"),

    # 6. Manual Enrollments
    path("enrollments/", AdminManualEnrollmentListView.as_view(), name="admin_enrollments"),

    # 7. Sidebar Navigation Menu
    path("navigation/", AdminNavigationMenuView.as_view(), name="admin_navigation_menu"),
]
