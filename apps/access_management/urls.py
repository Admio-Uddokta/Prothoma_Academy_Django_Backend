from django.urls import path
from apps.access_management.views import (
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
    path("administrator/permissions/", SystemPermissionListView.as_view(), name="system_permissions_list"),
    path("administrator/roles/", RoleDefaultPermissionsView.as_view(), name="role_default_permissions_list"),
    path("administrator/roles/<str:role_name>/", RoleDefaultPermissionsView.as_view(), name="role_default_permissions_detail"),
    path("administrator/users/<int:user_id>/permission-matrix/", UserPermissionMatrixView.as_view(), name="user_permission_matrix"),


    # 3. User Management
    path("administrator/users/", AdminUserManagementListView.as_view(), name="admin_users_list_create"),
    path("administrator/users/stats/", AdminUserStatsView.as_view(), name="admin_users_stats"),
    path("administrator/users/institution-list/", AdminInstitutionListView.as_view(), name="admin_institution_list"),
    path("administrator/users/level-list/", AdminLevelListView.as_view(), name="admin_level_list"),
    path("administrator/users/group-list/", AdminGroupListView.as_view(), name="admin_group_list"),
    path("administrator/users/teachers-search/", AdminTeacherSearchListView.as_view(), name="admin_teachers_search"),
    path("users/teachers-search/", AdminTeacherSearchListView.as_view(), name="admin_teachers_search_alias"),
    path("administrator/teachers/search/", AdminTeacherSearchListView.as_view(), name="admin_teachers_search_alias2"),
    path("teachers/search/", AdminTeacherSearchListView.as_view(), name="admin_teachers_search_alias3"),
    path("administrator/users/<int:pk>/", AdminUserManagementDetailView.as_view(), name="admin_user_detail_update_delete"),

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
    path("administrator/navigation/", AdminNavigationMenuView.as_view(), name="admin_navigation_menu_admin"),
]
