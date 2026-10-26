from django.test import TestCase
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole
from apps.administrator.models import AdminActivityLog, SystemPermission, UserSystemPermission
from apps.administrator.default_permissions import seed_default_permissions
from django.core.cache import cache
from apps.administrator.permission import (
    HasCustomPermission,
    clear_user_permission_cache,
    has_custom_permission,
)


class CustomPermissionSystemTests(TestCase):
    def setUp(self):
        cache.clear()
        # Seed permissions
        seed_default_permissions()

        # Super admin user
        self.super_admin = User.objects.create_user(
            email="superadmin@example.com",
            password="admin-password-123",
            role=UserRole.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
            is_active=True,
        )

        # Standard manager/staff user without permissions initially
        self.staff_user = User.objects.create_user(
            email="manager@example.com",
            password="manager-password-123",
            role=UserRole.MANAGER,
            is_staff=True,
            is_active=True,
        )

        self.client = APIClient()

    def test_seed_permissions_populates_matrix(self):
        count = SystemPermission.objects.count()
        self.assertGreater(count, 30)
        self.assertTrue(SystemPermission.objects.filter(codename="category.view").exists())
        self.assertTrue(SystemPermission.objects.filter(codename="course.edit").exists())
        self.assertTrue(SystemPermission.objects.filter(codename="payment.edit").exists())

    def test_super_admin_always_has_all_permissions(self):
        self.assertTrue(has_custom_permission(self.super_admin, "category.view"))
        self.assertTrue(has_custom_permission(self.super_admin, "anything.really"))

    def test_user_without_permission_is_denied(self):
        self.assertFalse(has_custom_permission(self.staff_user, "payment.edit"))

    def test_permission_matrix_get_and_post(self):
        self.client.force_authenticate(self.super_admin)

        # 1. GET Matrix
        get_resp = self.client.get(f"/api/administrator/users/{self.staff_user.pk}/permission-matrix/")
        self.assertEqual(get_resp.status_code, 200)
        self.assertIn("matrix", get_resp.data)
        self.assertIn("assigned_codenames", get_resp.data)
        self.assertEqual(len(get_resp.data["assigned_codenames"]), 0)

        # 2. POST Matrix update
        post_resp = self.client.post(
            f"/api/administrator/users/{self.staff_user.pk}/permission-matrix/",
            {
                "matrix": [
                    {"resource_slug": "course", "view": True, "edit": True, "delete": False},
                    {"resource_slug": "payment", "view": True, "edit": True, "delete": True},
                ]
            },
            format="json",
        )
        self.assertEqual(post_resp.status_code, 200)
        self.staff_user.refresh_from_db()

        self.assertTrue(has_custom_permission(self.staff_user, "course.view"))
        self.assertTrue(has_custom_permission(self.staff_user, "course.edit"))
        self.assertFalse(has_custom_permission(self.staff_user, "course.delete"))
        self.assertTrue(has_custom_permission(self.staff_user, "payment.edit"))

        # 3. Verify Activity Log was recorded
        log_count = AdminActivityLog.objects.filter(action="permission.matrix_updated").count()
        self.assertEqual(log_count, 1)

    def test_activity_log_list_view(self):
        self.client.force_authenticate(self.super_admin)

        AdminActivityLog.objects.create(
            actor=self.super_admin,
            action="test.action",
            resource="TestResource",
            description="Testing log entry",
        )

        response = self.client.get("/api/administrator/activity-logs/")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(response.data["pagination"]["total"], 0)

    def test_role_default_permissions_view(self):
        self.client.force_authenticate(self.super_admin)

        # 1. Test roles list
        response = self.client.get("/api/administrator/roles/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("roles", response.data)
        self.assertIn("admin", response.data["roles"])
        admin_data = response.data["roles"]["admin"]
        self.assertIsInstance(admin_data["permissions"], dict)
        self.assertTrue(admin_data["permissions"]["category"]["view"])
        self.assertTrue(admin_data["permissions"]["category"]["edit"])
        self.assertTrue(admin_data["permissions"]["category"]["delete"])

        # 2. Test admin role detail
        detail_resp = self.client.get("/api/administrator/roles/admin/")
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.data["role"], "admin")
        perms = detail_resp.data["permissions"]
        self.assertIsInstance(perms, dict)

        # Check new 3 resources
        self.assertTrue(perms["review"]["view"])
        self.assertTrue(perms["review"]["edit"])
        self.assertTrue(perms["review"]["delete"])

        self.assertTrue(perms["payment_method"]["view"])
        self.assertTrue(perms["payment_method"]["edit"])
        self.assertTrue(perms["payment_method"]["delete"])

        self.assertTrue(perms["terms_policy"]["view"])
        self.assertTrue(perms["terms_policy"]["edit"])
        self.assertFalse(perms["terms_policy"]["delete"])

        # Check manager resource for admin
        self.assertTrue(perms["manager"]["view"])
        self.assertTrue(perms["manager"]["edit"])
        self.assertTrue(perms["manager"]["delete"])

        # Check restricted actions for admin
        self.assertFalse(perms["user"]["delete"])
        self.assertFalse(perms["permission"]["view"])

        # 3. Test teacher role detail
        teacher_resp = self.client.get("/api/administrator/roles/teacher/")
        self.assertEqual(teacher_resp.status_code, 200)
        self.assertEqual(teacher_resp.data["role"], "teacher")
        teacher_perms = teacher_resp.data["permissions"]
        self.assertTrue(teacher_perms["manager"]["view"])
        self.assertTrue(teacher_perms["manager"]["edit"])
        self.assertTrue(teacher_perms["manager"]["delete"])
        # Teacher does not have access to manage system permissions
        self.assertFalse(teacher_perms["permission"]["view"])

    def test_navigation_menu_super_admin(self):
        self.client.force_authenticate(self.super_admin)
        response = self.client.get("/api/administrator/navigation/")
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data, list)
        access_mgmt = next((g for g in response.data if g["groupTitle"] == "Access Management"), None)
        self.assertIsNotNone(access_mgmt)
        access_item_names = [it["name"] for it in access_mgmt["items"]]
        self.assertIn("Managers", access_item_names)
        group_titles = [g["groupTitle"] for g in response.data]
        self.assertIn("Overview", group_titles)
        self.assertIn("Content Management", group_titles)
        self.assertIn("Access Management", group_titles)
        self.assertIn("Operations", group_titles)
        self.assertIn("General", group_titles)

    def test_navigation_menu_envelope_param(self):
        self.client.force_authenticate(self.super_admin)
        response = self.client.get("/api/administrator/navigation/?envelope=true")
        self.assertEqual(response.status_code, 200)
        self.assertIn("nav_groups", response.data)
        self.assertIn("allowed_paths", response.data)
        self.assertIn("/", response.data["allowed_paths"])
        self.assertIn("/users", response.data["allowed_paths"])

    def test_navigation_menu_filtered_for_restricted_user(self):
        self.client.force_authenticate(self.staff_user)
        response = self.client.get("/api/administrator/navigation/")
        self.assertEqual(response.status_code, 200)
        group_titles = [g["groupTitle"] for g in response.data]
        # Staff user without permissions should not have Access Management or Operations
        self.assertNotIn("Access Management", group_titles)
        self.assertNotIn("Operations", group_titles)
        # But should have Overview (Dashboard) and General (Help Center)
        self.assertIn("Overview", group_titles)
        self.assertIn("General", group_titles)

    def test_user_stats_view(self):
        self.client.force_authenticate(self.super_admin)
        response = self.client.get("/api/administrator/users/stats/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("cards", response.data)
        self.assertIn("stats", response.data)

        cards = response.data["cards"]
        self.assertEqual(len(cards), 6)

        card_keys = [c["key"] for c in cards]
        self.assertEqual(card_keys, ["total_user", "student", "teacher", "manager", "admin", "super_admin"])

        for card in cards:
            self.assertIn("title", card)
            self.assertIn("count", card)
            self.assertIn("change", card)
            self.assertIn("change_type", card)

        # Check total_user equals count of all users
        total_user_card = next(c for c in cards if c["key"] == "total_user")
        self.assertGreaterEqual(total_user_card["count"], 2)

    def test_user_list_with_include_stats(self):
        self.client.force_authenticate(self.super_admin)
        response = self.client.get("/api/administrator/users/?include_stats=true")
        self.assertEqual(response.status_code, 200)
        self.assertIn("cards", response.data)
        self.assertIn("stats", response.data)
        self.assertEqual(len(response.data["cards"]), 6)

    def test_pagination_page_links(self):
        self.client.force_authenticate(self.super_admin)
        response = self.client.get("/api/administrator/users/?limit=1&page=1")
        self.assertEqual(response.status_code, 200)
        pagination = response.data["pagination"]
        self.assertEqual(pagination["page"], 1)
        self.assertEqual(pagination["limit"], 1)
        self.assertIsNone(pagination["previous_page"])
        self.assertIsNone(pagination["previous_link"])
        self.assertIsNone(pagination["previous"])
        self.assertIn("page=2", pagination["next_page"])
        self.assertIsNotNone(pagination["next_link"])
        self.assertIn("page=2", pagination["next_link"])
        self.assertEqual(pagination["next_page_number"], 2)
        self.assertIsNone(pagination["previous_page_number"])
        self.assertIsNotNone(pagination["first_link"])
        self.assertIsNotNone(pagination["last_link"])


