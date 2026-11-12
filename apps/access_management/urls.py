from django.urls import path

from apps.access_management.views import (
    AdminGroupListView,
    AdminInstitutionListView,
    AdminLevelListView,
    AdminNavigationMenuView,
    AdminTeacherSearchListView,
    AdminUserManagementDetailView,
    AdminUserManagementListView,
    AdminUserStatsView,
    RoleDefaultPermissionsView,
    SystemPermissionListView,
    TeacherAssignedCategoriesView,
    TeacherManagerDetailView,
    TeacherManagerListCreateView,
    TeacherManagerMatrixTemplateView,
    UserPermissionMatrixView,
)

app_name = "access_management"

urlpatterns = [
    # 1. Roles & Permissions (Matrix)
    path("permissions/", SystemPermissionListView.as_view(), name="system_permissions_list"),
    path("roles/", RoleDefaultPermissionsView.as_view(), name="role_default_permissions_list"),
    path("roles/<str:role_name>/", RoleDefaultPermissionsView.as_view(), name="role_default_permissions_detail"),
    path("users/<int:user_id>/permission-matrix/", UserPermissionMatrixView.as_view(), name="user_permission_matrix"),

    # 2. User Management
    path("users/", AdminUserManagementListView.as_view(), name="admin_users_list_create"),
    path("users/stats/", AdminUserStatsView.as_view(), name="admin_users_stats"),
    path("users/institution-list/", AdminInstitutionListView.as_view(), name="admin_institution_list"),
    path("users/level-list/", AdminLevelListView.as_view(), name="admin_level_list"),
    path("users/group-list/", AdminGroupListView.as_view(), name="admin_group_list"),
    path("users/teachers-search/", AdminTeacherSearchListView.as_view(), name="admin_teachers_search"),
    path("users/<int:pk>/", AdminUserManagementDetailView.as_view(), name="admin_user_detail_update_delete"),
    path("teachers/<int:pk>/assigned-categories/", TeacherAssignedCategoriesView.as_view(), name="teacher_assigned_categories"),

    # 3. Teacher Perspective: Manager Management
    path("teacher-managers/", TeacherManagerListCreateView.as_view(), name="teacher_managers_list_create"),
    path("teacher-managers/matrix-template/", TeacherManagerMatrixTemplateView.as_view(), name="teacher_managers_matrix_template"),
    path("teacher-managers/<int:pk>/", TeacherManagerDetailView.as_view(), name="teacher_managers_detail_update_delete"),

    # 4. Sidebar Navigation Menu
    path("navigation/", AdminNavigationMenuView.as_view(), name="admin_navigation_menu"),
]
