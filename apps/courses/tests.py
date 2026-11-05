from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from django.contrib.auth import get_user_model

from apps.authentication.models import UserRole
from apps.courses.models import Category, Subcategory, Course
from apps.teacher_dashboard.models import TeacherProfile
from apps.access_management.models import SystemPermission, UserSystemPermission

User = get_user_model()


class CategorySubcategoryManagementTests(APITestCase):
    def setUp(self):
        # 1. Super Admin
        self.super_admin = User.objects.create_user(
            email="superadmin@test.com",
            password="Password123!",
            role=UserRole.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
            is_active=True,
        )

        # 2. Admin without permissions
        self.admin_no_perm = User.objects.create_user(
            email="admin_noperm@test.com",
            password="Password123!",
            role=UserRole.ADMIN,
            is_staff=True,
            is_active=True,
        )

        # 3. Admin with permissions
        self.admin_with_perm = User.objects.create_user(
            email="admin_perm@test.com",
            password="Password123!",
            role=UserRole.ADMIN,
            is_staff=True,
            is_active=True,
        )

        # Ensure SystemPermission objects exist
        self.perm_cat_view, _ = SystemPermission.objects.get_or_create(
            codename="category.view", defaults={"name": "View Categories"}
        )
        self.perm_cat_edit, _ = SystemPermission.objects.get_or_create(
            codename="category.edit", defaults={"name": "Edit Categories"}
        )
        self.perm_cat_delete, _ = SystemPermission.objects.get_or_create(
            codename="category.delete", defaults={"name": "Delete Categories"}
        )
        self.perm_subcat_view, _ = SystemPermission.objects.get_or_create(
            codename="subcategory.view", defaults={"name": "View Subcategories"}
        )
        self.perm_subcat_edit, _ = SystemPermission.objects.get_or_create(
            codename="subcategory.edit", defaults={"name": "Edit Subcategories"}
        )
        self.perm_subcat_delete, _ = SystemPermission.objects.get_or_create(
            codename="subcategory.delete", defaults={"name": "Delete Subcategories"}
        )

        # Assign permissions to admin_with_perm
        for perm in [
            self.perm_cat_view, self.perm_cat_edit, self.perm_cat_delete,
            self.perm_subcat_view, self.perm_subcat_edit, self.perm_subcat_delete
        ]:
            UserSystemPermission.objects.get_or_create(
                user=self.admin_with_perm, permission=perm
            )

        # 4. Teacher
        self.teacher_user = User.objects.create_user(
            email="teacher@test.com",
            password="Password123!",
            role=UserRole.TEACHER,
            is_active=True,
        )
        self.teacher_profile = getattr(self.teacher_user, 'teacher_profile', None)
        if not self.teacher_profile:
            self.teacher_profile, _ = TeacherProfile.objects.get_or_create(
                user=self.teacher_user, defaults={"full_name": "Test Teacher"}
            )

    # --------------------------------------------------------------------------
    # Requirement 1 & 2: Super Admin & Admin Permissions Flow
    # --------------------------------------------------------------------------
    def test_super_admin_can_create_and_manage_category_and_subcategory(self):
        self.client.force_authenticate(user=self.super_admin)

        # Create Category
        cat_resp = self.client.post("/api/teacher/courses/categories/", {
            "name": "HSC 27",
            "description": "HSC 2027 batch courses"
        })
        self.assertEqual(cat_resp.status_code, status.HTTP_201_CREATED)
        cat_id = cat_resp.data["data"]["id"]

        # Verify "Common" subcategory was auto-created
        category = Category.objects.get(pk=cat_id)
        self.assertEqual(category.subcategories.count(), 1)
        self.assertTrue(category.subcategories.filter(slug="common").exists())

        # Create Subcategory
        subcat_resp = self.client.post("/api/teacher/courses/subcategories/", {
            "category": cat_id,
            "name": "Science",
            "description": "Science group subjects"
        })
        self.assertEqual(subcat_resp.status_code, status.HTTP_201_CREATED)
        subcat_id = subcat_resp.data["data"]["id"]

        # Edit Category
        patch_cat_resp = self.client.patch(f"/api/teacher/courses/categories/{cat_id}/", {
            "name": "HSC 2027 Updated"
        })
        self.assertEqual(patch_cat_resp.status_code, status.HTTP_200_OK)

        # Edit Subcategory
        patch_subcat_resp = self.client.patch(f"/api/teacher/courses/subcategories/{subcat_id}/", {
            "name": "Higher Science"
        })
        self.assertEqual(patch_subcat_resp.status_code, status.HTTP_200_OK)

    def test_admin_with_permissions_can_create_and_edit(self):
        self.client.force_authenticate(user=self.admin_with_perm)

        # Create Category
        resp = self.client.post("/api/teacher/courses/categories/", {
            "name": "SSC 27",
            "description": "SSC 2027 courses"
        })
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        cat_id = resp.data["data"]["id"]

        # Create Subcategory
        sub_resp = self.client.post("/api/teacher/courses/subcategories/", {
            "category": cat_id,
            "name": "General Science",
        })
        self.assertEqual(sub_resp.status_code, status.HTTP_201_CREATED)

    def test_admin_without_permissions_is_denied(self):
        self.client.force_authenticate(user=self.admin_no_perm)

        # Create Category -> Forbidden
        resp = self.client.post("/api/teacher/courses/categories/", {
            "name": "Unauthorized Category",
        })
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        # Create Subcategory -> Forbidden
        cat = Category.objects.create(name="Existing Cat")
        sub_resp = self.client.post("/api/teacher/courses/subcategories/", {
            "category": cat.id,
            "name": "Unauthorized Subcat",
        })
        self.assertEqual(sub_resp.status_code, status.HTTP_403_FORBIDDEN)

    # --------------------------------------------------------------------------
    # Requirement 3: Teacher Restrictions
    # --------------------------------------------------------------------------
    def test_teacher_cannot_add_edit_or_delete_category_or_subcategory(self):
        self.client.force_authenticate(user=self.teacher_user)
        cat = Category.objects.create(name="Teacher Cat")
        subcat = Subcategory.objects.create(category=cat, name="Teacher Subcat")

        # Teacher cannot add category
        resp_add_cat = self.client.post("/api/teacher/courses/categories/", {"name": "New Cat by Teacher"})
        self.assertEqual(resp_add_cat.status_code, status.HTTP_403_FORBIDDEN)

        # Teacher cannot edit category
        resp_edit_cat = self.client.patch(f"/api/teacher/courses/categories/{cat.id}/", {"name": "Hacked Cat"})
        self.assertEqual(resp_edit_cat.status_code, status.HTTP_403_FORBIDDEN)

        # Teacher cannot delete category
        resp_del_cat = self.client.delete(f"/api/teacher/courses/categories/{cat.id}/")
        self.assertEqual(resp_del_cat.status_code, status.HTTP_403_FORBIDDEN)

        # Teacher cannot add subcategory
        resp_add_sub = self.client.post("/api/teacher/courses/subcategories/", {
            "category": cat.id,
            "name": "New Subcat by Teacher"
        })
        self.assertEqual(resp_add_sub.status_code, status.HTTP_403_FORBIDDEN)

        # Teacher cannot edit subcategory
        resp_edit_sub = self.client.patch(f"/api/teacher/courses/subcategories/{subcat.id}/", {"name": "Hacked Subcat"})
        self.assertEqual(resp_edit_sub.status_code, status.HTTP_403_FORBIDDEN)

        # Teacher cannot delete subcategory
        resp_del_sub = self.client.delete(f"/api/teacher/courses/subcategories/{subcat.id}/")
        self.assertEqual(resp_del_sub.status_code, status.HTTP_403_FORBIDDEN)

        # Teacher CAN view categories & subcategories (read-only for course creation)
        get_cat_resp = self.client.get("/api/teacher/courses/categories/")
        self.assertEqual(get_cat_resp.status_code, status.HTTP_200_OK)

        get_sub_resp = self.client.get("/api/teacher/courses/subcategories/")
        self.assertEqual(get_sub_resp.status_code, status.HTTP_200_OK)

    # --------------------------------------------------------------------------
    # Requirement 4: Subcategory Delete Protection (when courses exist)
    # --------------------------------------------------------------------------
    def test_subcategory_with_courses_cannot_be_deleted(self):
        self.client.force_authenticate(user=self.super_admin)

        cat = Category.objects.create(name="Protected Cat")
        subcat = Subcategory.objects.create(category=cat, name="Protected Subcat")

        # Create a course under this subcategory
        Course.objects.create(
            subcategory=subcat,
            teacher=self.teacher_profile,
            name="Physics 101",
            price=500
        )

        # Attempt to delete subcategory -> Should fail with 400 Bad Request
        del_resp = self.client.delete(f"/api/teacher/courses/subcategories/{subcat.id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("course", del_resp.data["message"].lower())
        self.assertEqual(Subcategory.objects.filter(pk=subcat.id).count(), 1)

        # Delete the course first
        Course.objects.filter(subcategory=subcat).delete()

        # Now subcategory deletion should succeed
        del_success_resp = self.client.delete(f"/api/teacher/courses/subcategories/{subcat.id}/")
        self.assertEqual(del_success_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(Subcategory.objects.filter(pk=subcat.id).count(), 0)

    # --------------------------------------------------------------------------
    # Requirement 5: Category Delete Protection (when subcategories exist)
    # --------------------------------------------------------------------------
    def test_category_with_subcategories_cannot_be_deleted(self):
        self.client.force_authenticate(user=self.super_admin)

        cat = Category.objects.create(name="Parent Cat")
        Subcategory.objects.create(category=cat, name="Child Subcat")

        # Attempt to delete category -> Should fail with 400 Bad Request
        del_resp = self.client.delete(f"/api/teacher/courses/categories/{cat.id}/")
        self.assertEqual(del_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("subcategory", del_resp.data["message"].lower())
        self.assertEqual(Category.objects.filter(pk=cat.id).count(), 1)

        # Delete child subcategories first
        cat.subcategories.all().delete()

        # Now category deletion should succeed
        del_success_resp = self.client.delete(f"/api/teacher/courses/categories/{cat.id}/")
        self.assertEqual(del_success_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(Category.objects.filter(pk=cat.id).count(), 0)

    # --------------------------------------------------------------------------
    # Search, Filtering, and Figma Metrics
    # --------------------------------------------------------------------------
    def test_category_and_subcategory_list_with_search_and_metrics(self):
        self.client.force_authenticate(user=self.super_admin)

        cat1 = Category.objects.create(name="HSC 27", description="Higher Secondary")
        cat2 = Category.objects.create(name="SSC 27", description="Secondary")

        Subcategory.objects.create(category=cat1, name="Science")
        Subcategory.objects.create(category=cat1, name="Commerce")
        Subcategory.objects.create(category=cat2, name="Arts")

        # 1. Categories listing with metrics
        resp = self.client.get("/api/teacher/courses/categories/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("metrics", resp.data)
        self.assertEqual(resp.data["metrics"]["total_categories"], 2)
        self.assertEqual(resp.data["metrics"]["total_subcategories"], 5)

        # 2. Search categories
        search_resp = self.client.get("/api/teacher/courses/categories/?search=HSC")
        self.assertEqual(search_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(search_resp.data["data"]), 1)
        self.assertEqual(search_resp.data["data"][0]["name"], "HSC 27")

        # 3. Subcategories flat list with category filter (All Categories dropdown in Figma)
        sub_resp = self.client.get(f"/api/teacher/courses/subcategories/?category_id={cat1.id}")
        self.assertEqual(sub_resp.status_code, status.HTTP_200_OK)
        # 3 subcategories: Common, Science, Commerce
        self.assertEqual(len(sub_resp.data["data"]), 3)
        subcat_names = [s["name"] for s in sub_resp.data["data"]]
        self.assertIn("Science", subcat_names)
        self.assertIn("Commerce", subcat_names)

    def test_legacy_teacher_dashboard_endpoints_compatibility(self):
        self.client.force_authenticate(user=self.super_admin)

        # Legacy category list
        resp = self.client.get('/api/student/courses/categories/sub-categories/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Legacy create category
        cat_resp = self.client.post('/api/teacher/courses/categories/', {'name': 'Legacy Cat'})
        self.assertEqual(cat_resp.status_code, status.HTTP_201_CREATED)
        cat_id = cat_resp.data['data']['id']

        # Legacy create subcategory
        sub_resp = self.client.post('/api/teacher/courses/subcategories/', {'category': cat_id, 'name': 'Legacy Sub'})
        self.assertEqual(sub_resp.status_code, status.HTTP_201_CREATED)

    def test_auto_common_subcategory_creation_and_deletion_protection(self):
        self.client.force_authenticate(user=self.super_admin)

        # 1. Create Category -> auto creates "Common" subcategory
        resp = self.client.post("/api/teacher/courses/categories/", {
            "name": "Auto Common Test Category"
        })
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        cat_id = resp.data["data"]["id"]

        cat = Category.objects.get(pk=cat_id)
        common_sub = cat.subcategories.filter(slug="common").first()
        self.assertIsNotNone(common_sub)
        self.assertEqual(common_sub.name, "Common")

        # 2. Add an additional subcategory
        extra_sub = Subcategory.objects.create(category=cat, name="Specialized Group")

        # 3. Attempting to delete category when additional subcategories exist -> 400
        del_blocked_resp = self.client.delete(f"/api/teacher/courses/categories/{cat.id}/")
        self.assertEqual(del_blocked_resp.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Remove extra subcategory
        extra_sub.delete()

        # 5. Add a course to Common subcategory
        course = Course.objects.create(
            subcategory=common_sub,
            teacher=self.teacher_profile,
            name="Common Course",
            price=0
        )

        # 6. Attempting to delete category when Common has courses -> 400
        del_course_blocked = self.client.delete(f"/api/teacher/courses/categories/{cat.id}/")
        self.assertEqual(del_course_blocked.status_code, status.HTTP_400_BAD_REQUEST)

        # 7. Remove course
        course.delete()

        # 8. Deleting category when only empty default Common exists -> 200 OK
        del_ok = self.client.delete(f"/api/teacher/courses/categories/{cat.id}/")
        self.assertEqual(del_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(Category.objects.filter(pk=cat_id).count(), 0)
