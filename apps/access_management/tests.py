from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole
from apps.access_management.models import SystemPermission, UserSystemPermission
from apps.monitor.models import ActivityLog
from apps.access_management.default_permissions import seed_default_permissions
from django.core.cache import cache
from apps.access_management.permissions import (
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
        resp_data = get_resp.data.get("data", get_resp.data)
        self.assertIn("matrix", resp_data)
        self.assertEqual(resp_data["total_assigned"], 0)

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
        log_count = ActivityLog.objects.filter(action="permission.matrix_updated").count()
        self.assertEqual(log_count, 1)

    def test_activity_log_list_view(self):
        self.client.force_authenticate(self.super_admin)

        ActivityLog.objects.create(
            actor=self.super_admin,
            action="test.action",
            resource="TestResource",
            description="Testing log entry",
        )

        response = self.client.get("/api/monitor/activity-logs/")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(response.data["pagination"]["total"], 0)

    def test_role_default_permissions_view(self):
        self.client.force_authenticate(self.super_admin)

        # 1. Test roles list
        response = self.client.get("/api/administrator/roles/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("roles", response.data["data"])
        self.assertIn("admin", response.data["data"]["roles"])
        admin_data = response.data["data"]["roles"]["admin"]
        self.assertEqual(admin_data["name"], "Admin / Staff")
        self.assertGreater(admin_data["total_assigned"], 0)

        # 2. Test admin role detail
        detail_resp = self.client.get("/api/administrator/roles/admin/")
        self.assertEqual(detail_resp.status_code, 200)
        admin_detail = detail_resp.data["data"]
        self.assertEqual(admin_detail["role"], "admin")
        self.assertIn("matrix", admin_detail)
        matrix = admin_detail["matrix"]

        # Check new 3 resources
        rev_row = next(r for r in matrix if r["resource_slug"] == "review")
        self.assertTrue(rev_row["view"])
        self.assertTrue(rev_row["edit"])
        self.assertTrue(rev_row["delete"])

        pm_row = next(r for r in matrix if r["resource_slug"] == "payment_method")
        self.assertTrue(pm_row["view"])
        self.assertTrue(pm_row["edit"])
        self.assertTrue(pm_row["delete"])

        tp_row = next(r for r in matrix if r["resource_slug"] == "terms_policy")
        self.assertTrue(tp_row["view"])
        self.assertTrue(tp_row["edit"])
        self.assertFalse(tp_row["delete"])

        # Check manager resource for admin
        mgr_row = next(r for r in matrix if r["resource_slug"] == "manager")
        self.assertTrue(mgr_row["view"])
        self.assertTrue(mgr_row["edit"])
        self.assertTrue(mgr_row["delete"])

        # Check restricted actions for admin
        user_row = next(r for r in matrix if r["resource_slug"] == "user")
        self.assertFalse(user_row["delete"])
        perm_row = next(r for r in matrix if r["resource_slug"] == "permission")
        self.assertFalse(perm_row["view"])

        # 3. Test teacher role detail
        teacher_resp = self.client.get("/api/administrator/roles/teacher/")
        self.assertEqual(teacher_resp.status_code, 200)
        teacher_detail = teacher_resp.data["data"]
        self.assertEqual(teacher_detail["role"], "teacher")
        t_matrix = teacher_detail["matrix"]
        t_mgr = next(r for r in t_matrix if r["resource_slug"] == "manager")
        self.assertTrue(t_mgr["view"])
        self.assertTrue(t_mgr["edit"])
        self.assertTrue(t_mgr["delete"])
        t_perm = next(r for r in t_matrix if r["resource_slug"] == "permission")
        self.assertFalse(t_perm["view"])

    def test_navigation_menu_super_admin(self):
        self.client.force_authenticate(self.super_admin)
        response = self.client.get("/api/administrator/navigation/")
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data, list)
        access_mgmt = next((g for g in response.data if g["groupTitle"] == "Access Management"), None)
        self.assertIsNotNone(access_mgmt)
        access_item_names = [it["name"] for it in access_mgmt["items"]]
        self.assertIn("User Management", access_item_names)
        self.assertIn("OTPs", access_item_names)
        group_titles = [g["groupTitle"] for g in response.data]
        self.assertIn("Overview", group_titles)
        self.assertIn("Monitor", group_titles)
        self.assertIn("Learning Management", group_titles)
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
        self.assertIn("page=2", pagination["next_page"])

    def test_institution_list_aggregates_from_student_and_teacher_profiles(self):
        from apps.student_dashboard.models import StudentProfile
        from apps.teacher_dashboard.models import TeacherProfile

        student_user = User.objects.create_user(
            email="student_inst@example.com",
            phone_number="01811111111",
            password="test-password-123",
            role=UserRole.STUDENT,
            is_active=True,
        )
        StudentProfile.objects.create(
            user=student_user,
            student_institution="Dhaka University",
        )

        teacher_user = User.objects.create_user(
            email="teacher_inst@example.com",
            phone_number="01822222222",
            password="test-password-123",
            role=UserRole.TEACHER,
            is_active=True,
        )
        TeacherProfile.objects.update_or_create(
            user=teacher_user,
            defaults={"teacher_institution": "Dhaka University"},
        )

        student_user2 = User.objects.create_user(
            email="student_inst2@example.com",
            phone_number="01833333333",
            password="test-password-123",
            role=UserRole.STUDENT,
            is_active=True,
        )
        StudentProfile.objects.create(
            user=student_user2,
            student_institution="BUET",
        )

        self.client.force_authenticate(self.super_admin)
        response = self.client.get("/api/administrator/users/institution-list/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["status"])
        data = response.data["data"]

        inst_names = [item["name"] for item in data]
        self.assertIn("Dhaka University", inst_names)
        self.assertIn("BUET", inst_names)

        du = next(item for item in data if item["name"] == "Dhaka University")
        self.assertEqual(du["student_count"], 1)
        self.assertEqual(du["teacher_count"], 1)
        self.assertEqual(du["total_users"], 2)

        search_resp = self.client.get("/api/administrator/users/institution-list/?search=BUET")
        self.assertEqual(search_resp.status_code, 200)
        self.assertEqual(len(search_resp.data["data"]), 1)
        self.assertEqual(search_resp.data["data"][0]["name"], "BUET")

        simple_resp = self.client.get("/api/administrator/users/institution-list/?simple=true&all=true")
        self.assertEqual(simple_resp.status_code, 200)
        self.assertIn("Dhaka University", simple_resp.data["data"])
        self.assertIn("BUET", simple_resp.data["data"])

    def test_user_management_filters_role_status_institution_level_group_date_and_search(self):
        from apps.student_dashboard.models import StudentProfile
        from apps.teacher_dashboard.models import TeacherProfile

        # Create student 1
        s1 = User.objects.create_user(
            email="filter_student1@example.com",
            phone_number="01711110001",
            password="test-password-123",
            full_name="Tanvir Ahmed",
            role=UserRole.STUDENT,
            is_active=True,
        )
        StudentProfile.objects.update_or_create(
            user=s1,
            defaults={
                "full_name": "Tanvir Ahmed",
                "student_institution": "Notre Dame College",
                "student_level": "HSC 1st Year",
                "student_group": "Science",
            },
        )

        # Create student 2 (inactive, Commerce, Class 10)
        s2 = User.objects.create_user(
            email="filter_student2@example.com",
            phone_number="01711110002",
            password="test-password-123",
            full_name="Karim Khan",
            role=UserRole.STUDENT,
            is_active=False,
        )
        StudentProfile.objects.update_or_create(
            user=s2,
            defaults={
                "full_name": "Karim Khan",
                "student_institution": "Dhaka City College",
                "student_level": "Class 10",
                "student_group": "Commerce",
            },
        )

        self.client.force_authenticate(self.super_admin)

        # 1. Filter by level
        resp_level = self.client.get("/api/administrator/users/?level=HSC 1st Year")
        self.assertEqual(resp_level.status_code, 200)
        emails_level = [u["email"] for u in resp_level.data["data"]]
        self.assertIn("filter_student1@example.com", emails_level)
        self.assertNotIn("filter_student2@example.com", emails_level)

        # Check response contains institution, level, group
        item_s1 = next(u for u in resp_level.data["data"] if u["email"] == "filter_student1@example.com")
        self.assertEqual(item_s1["level"], "HSC 1st Year")
        self.assertEqual(item_s1["group"], "Science")
        self.assertEqual(item_s1["institution"], "Notre Dame College")

        # 2. Filter by group
        resp_group = self.client.get("/api/administrator/users/?group=Commerce")
        self.assertEqual(resp_group.status_code, 200)
        emails_group = [u["email"] for u in resp_group.data["data"]]
        self.assertIn("filter_student2@example.com", emails_group)
        self.assertNotIn("filter_student1@example.com", emails_group)

        # 3. Filter by status (inactive)
        resp_status = self.client.get("/api/administrator/users/?status=inactive")
        self.assertEqual(resp_status.status_code, 200)
        emails_status = [u["email"] for u in resp_status.data["data"]]
        self.assertIn("filter_student2@example.com", emails_status)
        self.assertNotIn("filter_student1@example.com", emails_status)

        # 4. Filter by role
        resp_role = self.client.get("/api/administrator/users/?role=teacher")
        self.assertEqual(resp_role.status_code, 200)
        emails_role = [u["email"] for u in resp_role.data["data"]]
        self.assertNotIn("filter_student1@example.com", emails_role)

        # 5. Filter by search (name)
        resp_search = self.client.get("/api/administrator/users/?search=Tanvir")
        self.assertEqual(resp_search.status_code, 200)
        emails_search = [u["email"] for u in resp_search.data["data"]]
        self.assertIn("filter_student1@example.com", emails_search)
        self.assertNotIn("filter_student2@example.com", emails_search)

        # 6. Filter by date (today)
        from django.utils import timezone
        today_str = timezone.now().date().isoformat()
        resp_date = self.client.get(f"/api/administrator/users/?date={today_str}")
        self.assertEqual(resp_date.status_code, 200)
        self.assertTrue(len(resp_date.data["data"]) >= 2)

    def test_level_and_group_list_endpoints(self):
        from apps.student_dashboard.models import StudentProfile

        u = User.objects.create_user(
            email="lists_test_student@example.com",
            phone_number="01799990001",
            password="test-password-123",
            role=UserRole.STUDENT,
        )
        StudentProfile.objects.update_or_create(
            user=u,
            defaults={
                "student_level": "HSC 2nd Year",
                "student_group": "Humanities",
            },
        )

        self.client.force_authenticate(self.super_admin)

        # Level list
        level_resp = self.client.get("/api/administrator/users/level-list/")
        self.assertEqual(level_resp.status_code, 200)
        self.assertTrue(level_resp.data["status"])
        level_names = [item["name"] for item in level_resp.data["data"]]
        self.assertIn("HSC 2nd Year", level_names)

        # Group list
        group_resp = self.client.get("/api/administrator/users/group-list/")
        self.assertEqual(group_resp.status_code, 200)
        self.assertTrue(group_resp.data["status"])
        group_names = [item["name"] for item in group_resp.data["data"]]
        self.assertIn("Humanities", group_names)

    def test_admin_create_teacher_with_all_figma_fields(self):
        from apps.teacher_dashboard.models import TeacherProfile

        self.client.force_authenticate(self.super_admin)

        payload = {
            "full_name": "Professor Rafiqul Islam",
            "email": "dr.rafiqul@example.com",
            "phone_number": "01788880001",
            "password": "StrongPassword123!",
            "role": "teacher",
            "institution_name": "University of Dhaka",
            "education": "Ph.D in Applied Physics",
            "experience_years": 12,
            "teaching_subject": "Physics, Higher Mathematics",
            "bio": "Experienced educator with 12+ years of teaching excellence.",
            "quote": "Education is the most powerful weapon which you can use to change the world.",
            "account_verified": True,
            "admin_access": False,
        }

        resp = self.client.post("/api/administrator/users/", payload, format="json")
        self.assertEqual(resp.status_code, 201)
        data = resp.data["data"]
        self.assertEqual(data["full_name"], "Professor Rafiqul Islam")
        self.assertEqual(data["email"], "dr.rafiqul@example.com")
        self.assertEqual(data["role"], "teacher")
        self.assertEqual(data["institution"], "University of Dhaka")
        self.assertEqual(data["education"], "Ph.D in Applied Physics")
        self.assertEqual(data["experience_years"], 12)
        self.assertEqual(data["teaching_subject"], ["Physics", "Higher Mathematics"])
        self.assertEqual(data["bio"], "Experienced educator with 12+ years of teaching excellence.")
        self.assertEqual(data["quote"], "Education is the most powerful weapon which you can use to change the world.")
        self.assertTrue(data["is_verified"])

        # Check DB
        tp = TeacherProfile.objects.get(user__email="dr.rafiqul@example.com")
        self.assertEqual(tp.teacher_qualification, "Ph.D in Applied Physics")
        self.assertEqual(tp.teacher_experience_years, 12)
        self.assertEqual(tp.teacher_subject, ["Physics", "Higher Mathematics"])
        self.assertEqual(tp.bio, "Experienced educator with 12+ years of teaching excellence.")
        self.assertEqual(tp.quote, "Education is the most powerful weapon which you can use to change the world.")

    def test_admin_teacher_search_for_manager_assignment(self):
        from apps.teacher_dashboard.models import TeacherProfile

        # Create two teachers
        t1 = User.objects.create_user(
            email="search_teacher1@example.com",
            phone_number="01711119991",
            password="test-password-123",
            full_name="Mahmudur Rahman",
            role=UserRole.TEACHER,
        )
        TeacherProfile.objects.update_or_create(
            user=t1,
            defaults={
                "full_name": "Mahmudur Rahman",
                "teacher_institution": "Dhaka City College",
                "teacher_qualification": "M.Sc in Chemistry",
                "teacher_subject": ["Chemistry"],
            },
        )

        t2 = User.objects.create_user(
            email="search_teacher2@example.com",
            phone_number="01711119992",
            password="test-password-123",
            full_name="Fatima Khatun",
            role=UserRole.TEACHER,
        )
        TeacherProfile.objects.update_or_create(
            user=t2,
            defaults={
                "full_name": "Fatima Khatun",
                "teacher_institution": "Viqarunnisa Noon School",
                "teacher_qualification": "B.Sc in Biology",
                "teacher_subject": ["Biology"],
            },
        )

        self.client.force_authenticate(self.super_admin)

        # 1. Search by name with limit 3 (default)
        resp = self.client.get("/api/administrator/users/teachers-search/?search=Mahmudur")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["status"])
        results = resp.data["data"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Mahmudur Rahman")
        self.assertEqual(results[0]["email"], "search_teacher1@example.com")
        self.assertEqual(results[0]["institution"], "Dhaka City College")
        self.assertEqual(results[0]["qualification"], "M.Sc in Chemistry")

        # 2. Search alias route
        resp_alias = self.client.get("/api/administrator/teachers/search/?search=Fatima")
        self.assertEqual(resp_alias.status_code, 200)
        self.assertEqual(len(resp_alias.data["data"]), 1)
        self.assertEqual(resp_alias.data["data"][0]["name"], "Fatima Khatun")

    def test_admin_create_manager_with_assigned_teacher_and_unassign(self):
        from apps.teacher_dashboard.models import TeacherProfile, TeacherAccess

        # Create a teacher
        t_user = User.objects.create_user(
            email="assign_target_teacher@example.com",
            phone_number="01722228881",
            password="test-password-123",
            full_name="Target Teacher",
            role=UserRole.TEACHER,
        )
        t_prof, _ = TeacherProfile.objects.update_or_create(
            user=t_user,
            defaults={"full_name": "Target Teacher", "teacher_institution": "Rajuk Uttara Model College"},
        )

        self.client.force_authenticate(self.super_admin)

        # 1. Create manager assigned to this teacher
        mgr_payload = {
            "full_name": "Assigned Manager",
            "email": "manager_assigned@example.com",
            "phone_number": "01733337771",
            "password": "Password123!",
            "role": "manager",
            "assigned_teacher_id": t_prof.id,
            "account_verified": True,
        }
        create_resp = self.client.post("/api/administrator/users/", mgr_payload, format="json")
        self.assertEqual(create_resp.status_code, 201)
        mgr_data = create_resp.data["data"]
        self.assertEqual(mgr_data["role"], "manager")
        self.assertIsNotNone(mgr_data["assigned_teacher"])
        self.assertEqual(mgr_data["assigned_teacher"]["name"], "Target Teacher")

        mgr_user = User.objects.get(email="manager_assigned@example.com")
        self.assertTrue(TeacherAccess.objects.filter(grantee=mgr_user, teacher=t_prof).exists())

        # 2. Unassign teacher via PATCH (Figma Layer: 'Add/edit manager - assigned' -> click remove)
        unassign_payload = {
            "assigned_teacher_id": None,
        }
        patch_resp = self.client.patch(f"/api/administrator/users/{mgr_user.id}/", unassign_payload, format="json")
        self.assertEqual(patch_resp.status_code, 200)
        updated_data = patch_resp.data["data"]
        self.assertIsNone(updated_data["assigned_teacher"])
        self.assertFalse(TeacherAccess.objects.filter(grantee=mgr_user).exists())

    def test_admin_patch_teacher_and_student_details(self):
        from apps.teacher_dashboard.models import TeacherProfile
        from apps.student_dashboard.models import StudentProfile

        self.client.force_authenticate(self.super_admin)

        # Create teacher
        t_user = User.objects.create_user(
            email="patch_teacher@example.com",
            phone_number="01755554441",
            password="test-password-123",
            full_name="Patch Teacher Initial",
            role=UserRole.TEACHER,
        )
        TeacherProfile.objects.update_or_create(
            user=t_user,
            defaults={
                "full_name": "Patch Teacher Initial",
                "teacher_institution": "Initial School",
                "teacher_qualification": "B.Sc",
                "teacher_experience_years": 3,
            },
        )

        # PATCH teacher details
        patch_payload = {
            "full_name": "Patch Teacher Updated",
            "institution_name": "Updated University",
            "education": "M.Sc & M.Ed",
            "experience_years": 7,
            "teaching_subject": "Math, Statistics",
            "bio": "Updated Teacher Bio",
            "quote": "Success is no accident.",
            "is_verified": False,
        }
        resp = self.client.patch(f"/api/administrator/users/{t_user.id}/", patch_payload, format="json")
        self.assertEqual(resp.status_code, 200)
        data = resp.data["data"]
        self.assertEqual(data["full_name"], "Patch Teacher Updated")
        self.assertEqual(data["institution"], "Updated University")
        self.assertEqual(data["education"], "M.Sc & M.Ed")
        self.assertEqual(data["experience_years"], 7)
        self.assertEqual(data["teaching_subject"], ["Math", "Statistics"])
        self.assertEqual(data["bio"], "Updated Teacher Bio")
        self.assertEqual(data["quote"], "Success is no accident.")
        self.assertFalse(data["is_verified"])

        tp = TeacherProfile.objects.get(user=t_user)
        self.assertEqual(tp.teacher_institution, "Updated University")
        self.assertEqual(tp.teacher_qualification, "M.Sc & M.Ed")
        self.assertEqual(tp.teacher_experience_years, 7)
        self.assertEqual(tp.bio, "Updated Teacher Bio")

    def test_admin_create_and_update_manager_admin_superadmin_full_name_and_picture(self):
        from apps.access_management.models import ManagerProfile

        self.client.force_authenticate(self.super_admin)
        gif_bytes = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"

        # 1. Create Manager with full_name & profile_picture
        mgr_pic = SimpleUploadedFile("mgr_avatar.gif", gif_bytes, content_type="image/gif")
        mgr_payload = {
            "email": "manager_full_test@example.com",
            "phone_number": "01788880001",
            "password": "Password123!",
            "confirm_password": "Password123!",
            "full_name": "Prothoma Manager User",
            "role": "manager",
            "profile_picture": mgr_pic,
        }
        res_mgr = self.client.post("/api/administrator/users/", mgr_payload, format="multipart")
        self.assertEqual(res_mgr.status_code, 201)
        mgr_data = res_mgr.data["data"]
        self.assertEqual(mgr_data["full_name"], "Prothoma Manager User")
        self.assertIsNotNone(mgr_data.get("profile_picture"))
        self.assertIn("profile_pictures", mgr_data["profile_picture"])
        mgr_id = mgr_data["id"]

        # Check DB persistence
        mgr_user = User.objects.get(pk=mgr_id)
        self.assertEqual(mgr_user.full_name, "Prothoma Manager User")
        self.assertEqual(mgr_user.get_full_name(), "Prothoma Manager User")
        mp = ManagerProfile.objects.filter(user=mgr_user).first()
        self.assertIsNotNone(mp)
        self.assertEqual(mp.full_name, "Prothoma Manager User")
        self.assertTrue(bool(mp.profile_picture))

        # 2. PATCH Manager full_name & new profile_picture
        mgr_pic_updated = SimpleUploadedFile("mgr_updated.gif", gif_bytes, content_type="image/gif")
        patch_res = self.client.patch(
            f"/api/administrator/users/{mgr_id}/",
            {
                "full_name": "Updated Manager Prothoma",
                "profile_picture": mgr_pic_updated,
            },
            format="multipart",
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.data["data"]["full_name"], "Updated Manager Prothoma")
        self.assertIn("profile_pictures", patch_res.data["data"]["profile_picture"])

        mgr_user.refresh_from_db()
        self.assertEqual(mgr_user.full_name, "Updated Manager Prothoma")

        # 3. PUT Manager full_name
        put_res = self.client.put(
            f"/api/administrator/users/{mgr_id}/",
            {"full_name": "Manager Full Name Via PUT"},
            format="json",
        )
        self.assertEqual(put_res.status_code, 200)
        self.assertEqual(put_res.data["data"]["full_name"], "Manager Full Name Via PUT")

        # 4. Create Admin with full_name & profile_picture
        admin_pic = SimpleUploadedFile("admin_avatar.gif", gif_bytes, content_type="image/gif")
        admin_payload = {
            "email": "admin_full_test@example.com",
            "phone_number": "01788880002",
            "password": "Password123!",
            "confirm_password": "Password123!",
            "full_name": "Prothoma Admin User",
            "role": "admin",
            "profile_picture": admin_pic,
        }
        res_admin = self.client.post("/api/administrator/users/", admin_payload, format="multipart")
        self.assertEqual(res_admin.status_code, 201)
        admin_data = res_admin.data["data"]
        self.assertEqual(admin_data["full_name"], "Prothoma Admin User")
        self.assertIsNotNone(admin_data.get("profile_picture"))
        admin_id = admin_data["id"]

        admin_user = User.objects.get(pk=admin_id)
        self.assertEqual(admin_user.full_name, "Prothoma Admin User")
        admin_mp = ManagerProfile.objects.filter(user=admin_user).first()
        self.assertIsNotNone(admin_mp)
        self.assertEqual(admin_mp.full_name, "Prothoma Admin User")
        self.assertTrue(bool(admin_mp.profile_picture))

        # 5. GET User detail by ID returns full_name and profile_picture
        get_res = self.client.get(f"/api/administrator/users/{admin_id}/")
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.data["data"]["full_name"], "Prothoma Admin User")
        self.assertIsNotNone(get_res.data["data"]["profile_picture"])

    def test_role_default_permissions_save_and_dynamic_matrix(self):
        from apps.access_management.models import RoleSystemPermission

        self.client.force_authenticate(self.super_admin)

        # 1. GET admin role: Course should have publish, Category should not have publish
        resp = self.client.get("/api/administrator/roles/admin/")
        self.assertEqual(resp.status_code, 200)
        matrix = resp.data["data"]["matrix"]

        course_row = next(r for r in matrix if r["resource_slug"] == "course")
        self.assertIn("publish", course_row)
        self.assertTrue(course_row["publish"])
        self.assertTrue(course_row["view"])
        self.assertTrue(course_row["edit"])
        self.assertTrue(course_row["delete"])

        cat_row = next(r for r in matrix if r["resource_slug"] == "category")
        self.assertNotIn("publish", cat_row)
        self.assertTrue(cat_row["view"])

        # 2. POST modify default permissions for Teacher role (Figma: Modify Default Permission [Save Permission])
        post_payload = {
            "matrix": [
                {"resource_slug": "course", "view": True, "edit": True, "delete": False, "publish": True},
                {"resource_slug": "bundle", "view": True, "edit": True, "delete": False, "publish": False},
                {"resource_slug": "category", "view": True, "edit": False, "delete": False},
            ]
        }
        post_resp = self.client.post("/api/administrator/roles/teacher/", post_payload, format="json")
        self.assertEqual(post_resp.status_code, 200)
        self.assertTrue(post_resp.data["status"])
        self.assertEqual(post_resp.data["data"]["role"], "teacher")
        self.assertGreater(post_resp.data["data"]["total_assigned"], 0)

        # Check in DB
        self.assertTrue(RoleSystemPermission.objects.filter(role="teacher", permission__codename="course.publish").exists())

        # 3. GET teacher role reflects the saved permissions
        get_teacher = self.client.get("/api/administrator/roles/teacher/")
        self.assertEqual(get_teacher.status_code, 200)
        teacher_matrix = get_teacher.data["data"]["matrix"]
        t_course = next(r for r in teacher_matrix if r["resource_slug"] == "course")
        self.assertTrue(t_course["publish"])
        self.assertTrue(t_course["edit"])
        self.assertFalse(t_course["delete"])

        # 4. PUT with {"permissions": ["course.view", "course.edit"]}
        put_resp = self.client.put(
            "/api/administrator/roles/teacher/",
            {"permissions": ["course.view", "course.edit"]},
            format="json",
        )
        self.assertEqual(put_resp.status_code, 200)
        self.assertEqual(put_resp.data["data"]["total_assigned"], 2)

        # 5. PATCH with raw list
        patch_resp = self.client.patch(
            "/api/administrator/roles/teacher/",
            ["course.view"],
            format="json",
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.data["data"]["total_assigned"], 1)

        # 6. Admin user can update permissions
        admin_user = User.objects.create_user(
            email="admin_role_updater@example.com",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            is_staff=True,
            is_active=True,
        )
        self.client.force_authenticate(admin_user)
        admin_put_resp = self.client.put(
            "/api/administrator/roles/teacher/",
            {"permissions": ["course.view", "course.edit"]},
            format="json",
        )
        self.assertEqual(admin_put_resp.status_code, 200)
        self.assertEqual(admin_put_resp.data["data"]["total_assigned"], 2)

    def test_user_permission_matrix_with_publish_action(self):
        self.client.force_authenticate(self.super_admin)

        # 1. GET user permission matrix: verify Course has publish, OTP has no publish
        get_resp = self.client.get(f"/api/administrator/users/{self.staff_user.id}/permission-matrix/")
        self.assertEqual(get_resp.status_code, 200)
        self.assertIn("data", get_resp.data)
        matrix = get_resp.data["data"]["matrix"]

        course_row = next(r for r in matrix if r["resource_slug"] == "course")
        self.assertIn("publish", course_row)
        self.assertFalse(course_row["publish"])

        otp_row = next(r for r in matrix if r["resource_slug"] == "otp")
        self.assertNotIn("publish", otp_row)

        # 2. POST update user permissions with publish
        post_payload = {
            "matrix": [
                {"resource_slug": "course", "view": True, "edit": True, "delete": False, "publish": True},
            ]
        }
        post_resp = self.client.post(
            f"/api/administrator/users/{self.staff_user.id}/permission-matrix/",
            post_payload,
            format="json",
        )
        self.assertEqual(post_resp.status_code, 200)

        # Check custom permission for user
        self.staff_user.refresh_from_db()
        self.assertTrue(has_custom_permission(self.staff_user, "course.publish"))
        self.assertTrue(has_custom_permission(self.staff_user, "course.view"))
        self.assertFalse(has_custom_permission(self.staff_user, "course.delete"))


class TeacherManagerPerspectiveAPITests(TestCase):
    """
    Tests for Teacher Perspective: Manager Management (Figma #960:15709 & #960:19720).
    Verifies:
      1. Default 9-resource permission matrix template
      2. Manager creation with default vs custom matrix
      3. Manager cards listing with Active/Inactive badge
      4. Single manager detail + 9-resource matrix
      5. Manager update (info + permission matrix)
      6. Manager status toggle
      7. Manager deletion
      8. Role-based security and isolation between teachers
    """

    def setUp(self):
        cache.clear()
        seed_default_permissions()

        from apps.teacher_dashboard.models import TeacherProfile

        # Teacher 1
        self.teacher1_user = User.objects.create_user(
            email="teacher1@example.com",
            phone_number="01811111111",
            password="teacher1-password-123",
            role=UserRole.TEACHER,
            is_active=True,
        )
        self.teacher1_profile, _ = TeacherProfile.objects.update_or_create(
            user=self.teacher1_user,
            defaults={
                "full_name": "Mahmudur Rahman",
                "phone_number": "01811111111",
                "teacher_institution": "Dhaka College",
            },
        )

        # Teacher 2 (for cross-teacher isolation tests)
        self.teacher2_user = User.objects.create_user(
            email="teacher2@example.com",
            phone_number="01822222222",
            password="teacher2-password-123",
            role=UserRole.TEACHER,
            is_active=True,
        )
        self.teacher2_profile, _ = TeacherProfile.objects.update_or_create(
            user=self.teacher2_user,
            defaults={
                "full_name": "Nusrat Jahan",
                "phone_number": "01822222222",
            },
        )

        # Student user (for unauthorized check)
        self.student_user = User.objects.create_user(
            email="student@example.com",
            phone_number="01833333333",
            password="student-password-123",
            role=UserRole.STUDENT,
            is_active=True,
        )

        self.client = APIClient()

    def test_matrix_template_returns_exact_9_figma_resources(self):
        self.client.force_authenticate(self.teacher1_user)
        resp = self.client.get("/api/access-management/teacher-managers/matrix-template/")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["status"])

        resources = resp.data["data"]["resources"]
        self.assertEqual(len(resources), 9)

        expected_slugs = [
            "course", "bundle", "module", "lesson", "video",
            "mcq", "quiz", "cq_practice", "cq_exam"
        ]
        returned_slugs = [r["resource_slug"] for r in resources]
        self.assertEqual(returned_slugs, expected_slugs)

        # Figma default check: View, Edit, Publish = True; Delete = False
        for row in resources:
            self.assertTrue(row["view"])
            self.assertTrue(row["edit"])
            self.assertFalse(row["delete"])
            self.assertTrue(row["publish"])

    def test_teacher_create_manager_with_default_matrix(self):
        from apps.teacher_dashboard.models import TeacherAccess
        from apps.access_management.models import ManagerProfile

        self.client.force_authenticate(self.teacher1_user)
        payload = {
            "full_name": "Ebrahim Mollah",
            "email": "ebrahim@example.com",
            "phone_number": "01755555551",
            "password": "ManagerPass123!",
            "confirm_password": "ManagerPass123!",
            "account_status": True,
        }
        resp = self.client.post("/api/access-management/teacher-managers/", payload, format="json")
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(resp.data["status"])

        manager_id = resp.data["data"]["id"]
        manager_user = User.objects.get(pk=manager_id)
        self.assertEqual(manager_user.role, UserRole.MANAGER)
        self.assertTrue(manager_user.is_active)
        self.assertEqual(resp.data["data"]["status"], "Active")

        # Verify ManagerProfile
        mp = ManagerProfile.objects.filter(user=manager_user).first()
        self.assertIsNotNone(mp)
        self.assertEqual(mp.full_name, "Ebrahim Mollah")

        # Verify TeacherAccess assignment
        access = TeacherAccess.objects.filter(grantee=manager_user, teacher=self.teacher1_profile).first()
        self.assertIsNotNone(access)

        # Verify default permissions granted in UserSystemPermission (edit covers both add and edit)
        self.assertTrue(has_custom_permission(manager_user, "course.view"))
        self.assertTrue(has_custom_permission(manager_user, "course.edit"))
        self.assertTrue(has_custom_permission(manager_user, "course.publish"))
        self.assertFalse(has_custom_permission(manager_user, "course.delete"))

    def test_teacher_create_manager_with_custom_matrix(self):
        self.client.force_authenticate(self.teacher1_user)
        payload = {
            "full_name": "Md Badsha",
            "email": "badsha@example.com",
            "phone_number": "01755555552",
            "password": "ManagerPass123!",
            "confirm_password": "ManagerPass123!",
            "account_status": False,  # Inactive
            "matrix": [
                {
                    "resource_slug": "course",
                    "view": True,
                    "edit": False,
                    "delete": True,  # Explicitly grant delete
                    "publish": False,
                },
                {
                    "resource_slug": "bundle",
                    "view": True,
                    "edit": True,
                    "delete": False,
                    "publish": True,
                },
            ],
        }
        resp = self.client.post("/api/access-management/teacher-managers/", payload, format="json")
        self.assertEqual(resp.status_code, 201)

        manager_id = resp.data["data"]["id"]
        manager_user = User.objects.get(pk=manager_id)
        self.assertFalse(manager_user.is_active)
        self.assertEqual(resp.data["data"]["status"], "Inactive")

        # Verify UserSystemPermission assignments in DB
        granted_codenames = set(
            UserSystemPermission.objects.filter(user=manager_user)
            .values_list("permission__codename", flat=True)
        )
        self.assertIn("course.view", granted_codenames)
        self.assertIn("course.delete", granted_codenames)
        self.assertNotIn("course.edit", granted_codenames)
        self.assertIn("bundle.view", granted_codenames)
        self.assertIn("bundle.publish", granted_codenames)

        # When activated, has_custom_permission returns True
        manager_user.is_active = True
        manager_user.save()
        clear_user_permission_cache(manager_user.pk)
        self.assertTrue(has_custom_permission(manager_user, "course.view"))
        self.assertTrue(has_custom_permission(manager_user, "course.delete"))
        self.assertFalse(has_custom_permission(manager_user, "course.edit"))

    def test_teacher_list_assigned_managers_and_stats(self):
        # Create two managers under Teacher 1 (one active, one inactive)
        self.client.force_authenticate(self.teacher1_user)

        self.client.post("/api/access-management/teacher-managers/", {
            "full_name": "Active Manager",
            "email": "active_mgr@example.com",
            "phone_number": "01766666661",
            "password": "password-123",
            "confirm_password": "password-123",
            "account_status": True,
        }, format="json")

        self.client.post("/api/access-management/teacher-managers/", {
            "full_name": "Inactive Manager",
            "email": "inactive_mgr@example.com",
            "phone_number": "01766666662",
            "password": "password-123",
            "confirm_password": "password-123",
            "account_status": False,
        }, format="json")

        # GET managers
        resp = self.client.get("/api/access-management/teacher-managers/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["data"]), 2)
        self.assertEqual(resp.data["stats"]["total_managers"], 2)
        self.assertEqual(resp.data["stats"]["active_managers"], 1)
        self.assertEqual(resp.data["stats"]["inactive_managers"], 1)

        # Filter by status
        resp_active = self.client.get("/api/access-management/teacher-managers/?status=active")
        self.assertEqual(resp_active.status_code, 200)
        self.assertEqual(len(resp_active.data["data"]), 1)
        self.assertEqual(resp_active.data["data"][0]["status"], "Active")

        # Teacher 2 sees zero managers
        self.client.force_authenticate(self.teacher2_user)
        resp_t2 = self.client.get("/api/access-management/teacher-managers/")
        self.assertEqual(resp_t2.status_code, 200)
        self.assertEqual(len(resp_t2.data["data"]), 0)

    def test_teacher_manager_detail_update_and_delete(self):
        # Create manager under Teacher 1
        self.client.force_authenticate(self.teacher1_user)
        create_resp = self.client.post("/api/access-management/teacher-managers/", {
            "full_name": "Test Manager",
            "email": "test_mgr@example.com",
            "phone_number": "01777777771",
            "password": "InitialPass123!",
            "confirm_password": "InitialPass123!",
        }, format="json")
        manager_id = create_resp.data["data"]["id"]

        # 1. GET detail
        detail_resp = self.client.get(f"/api/access-management/teacher-managers/{manager_id}/")
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.data["data"]["full_name"], "Test Manager")
        self.assertEqual(len(detail_resp.data["data"]["matrix"]), 9)

        # 2. PATCH update name, status, and permissions
        patch_payload = {
            "full_name": "Updated Manager Name",
            "account_status": False,
            "matrix": [
                {
                    "resource_slug": "course",
                    "view": True,
                    "add": True,
                    "edit": True,
                    "delete": True,
                    "publish": True,
                }
            ],
        }
        patch_resp = self.client.patch(
            f"/api/access-management/teacher-managers/{manager_id}/",
            patch_payload,
            format="json",
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.data["data"]["full_name"], "Updated Manager Name")
        self.assertFalse(patch_resp.data["data"]["is_active"])
        self.assertEqual(patch_resp.data["data"]["status"], "Inactive")

        # 3. Status toggle via PATCH
        toggle_resp = self.client.patch(
            f"/api/access-management/teacher-managers/{manager_id}/",
            {"is_active": True},
            format="json",
        )
        self.assertEqual(toggle_resp.status_code, 200)
        self.assertTrue(toggle_resp.data["data"]["is_active"])
        self.assertEqual(toggle_resp.data["data"]["status"], "Active")

        # 4. DELETE
        del_resp = self.client.delete(f"/api/access-management/teacher-managers/{manager_id}/")
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(User.objects.filter(pk=manager_id).exists())

    def test_security_teacher_cannot_access_other_teachers_manager(self):
        # Teacher 1 creates a manager
        self.client.force_authenticate(self.teacher1_user)
        create_resp = self.client.post("/api/access-management/teacher-managers/", {
            "full_name": "Teacher1 Mgr",
            "email": "t1mgr@example.com",
            "phone_number": "01788888881",
            "password": "Password123!",
            "confirm_password": "Password123!",
        }, format="json")
        manager_id = create_resp.data["data"]["id"]

        # Teacher 2 tries to GET or DELETE Teacher 1's manager
        self.client.force_authenticate(self.teacher2_user)
        get_resp = self.client.get(f"/api/access-management/teacher-managers/{manager_id}/")
        self.assertEqual(get_resp.status_code, 403)

        del_resp = self.client.delete(f"/api/access-management/teacher-managers/{manager_id}/")
        self.assertEqual(del_resp.status_code, 403)

        # Student user tries to access
        self.client.force_authenticate(self.student_user)
        student_resp = self.client.get("/api/access-management/teacher-managers/")
        self.assertEqual(student_resp.status_code, 403)

