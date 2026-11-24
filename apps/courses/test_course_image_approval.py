from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.access_management.approval_views import approval_payload, apply_approval_request
from apps.authentication.models import User, UserRole
from apps.courses.models import Category, Course, Subcategory
from apps.operations.models import ApprovalRequest
from apps.teacher_dashboard.models import TeacherProfile


class CourseImageApprovalTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.teacher_user = User.objects.create_user(
            email="teacher_approval@example.com",
            password="password-123",
            role=UserRole.TEACHER,
            full_name="Teacher Approval",
            is_active=True,
            is_verified=True,
        )
        self.teacher_profile, _ = TeacherProfile.objects.update_or_create(
            user=self.teacher_user,
            defaults={"full_name": "Teacher Approval"},
        )
        self.category = Category.objects.create(name="Science", slug="science")
        self.subcategory = Subcategory.objects.create(
            category=self.category, name="Physics", slug="physics"
        )
        self.teacher_profile.assigned_categories.add(self.category)

        # 1x1 GIF
        self.gif_bytes = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"

    def test_approval_payload_stages_uploaded_file(self):
        f = SimpleUploadedFile("physics_cover.gif", self.gif_bytes, content_type="image/gif")
        data = {"name": "Physics 101", "cover_image": f}
        payload = approval_payload(data)

        self.assertEqual(payload["name"], "Physics 101")
        self.assertIn("cover_image", payload)
        self.assertTrue(isinstance(payload["cover_image"], str))
        self.assertIn("course_covers", payload["cover_image"])
        self.assertIn("physics_cover.gif", payload["cover_image"])

    def test_approval_payload_keeps_image_url_string(self):
        data = {"name": "Chemistry 101", "cover_image": "https://example.com/chem.png"}
        payload = approval_payload(data)

        self.assertEqual(payload["name"], "Chemistry 101")
        self.assertEqual(payload["cover_image"], "https://example.com/chem.png")

    def test_teacher_creates_course_with_uploaded_image_file(self):
        self.client.force_authenticate(user=self.teacher_user)
        f = SimpleUploadedFile("course_cover.gif", self.gif_bytes, content_type="image/gif")

        response = self.client.post(
            "/api/teacher/courses/list/",
            {
                "name": "New Advanced Physics",
                "category": self.category.id,
                "subcategory": self.subcategory.id,
                "price": "500.00",
                "cover_image": f,
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 202)
        self.assertIn("approval_id", response.data)
        approval_id = response.data["approval_id"]

        approval = ApprovalRequest.objects.get(pk=approval_id)
        self.assertEqual(approval.status, "pending")
        staged_payload = approval.content_payload.get("payload", {})
        self.assertEqual(staged_payload.get("name"), "New Advanced Physics")
        self.assertTrue(bool(staged_payload.get("cover_image")))
        self.assertIn("course_covers", staged_payload.get("cover_image"))

        # Now approve it
        apply_approval_request(approval, None)
        approval.status = "approved"
        approval.save()

        # Verify course was created with cover image path
        created_course = Course.objects.filter(name="New Advanced Physics").first()
        self.assertIsNotNone(created_course)
        self.assertTrue(bool(created_course.cover_image))
        self.assertIn("course_covers", created_course.cover_image.name)

    def test_teacher_creates_course_with_image_url(self):
        self.client.force_authenticate(user=self.teacher_user)

        response = self.client.post(
            "/api/teacher/courses/list/",
            {
                "name": "Astronomy 101",
                "category": self.category.id,
                "subcategory": self.subcategory.id,
                "price": "300.00",
                "cover_image": "https://example.com/astro.png",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 202)
        self.assertIn("approval_id", response.data)
        approval_id = response.data["approval_id"]

        approval = ApprovalRequest.objects.get(pk=approval_id)
        staged_payload = approval.content_payload.get("payload", {})
        self.assertEqual(staged_payload.get("cover_image"), "https://example.com/astro.png")

    def test_course_slug_not_corrupted_on_update(self):
        from apps.courses.serializers import CourseWriteSerializer

        # 1. Create a course
        serializer = CourseWriteSerializer(data={
            "name": "Physics Basics",
            "category": self.category.id,
            "subcategory": self.subcategory.id,
            "regular_price": "500.00",
            "teachers": [self.teacher_profile.id],
        }, context={"request": type("Req", (), {"user": self.teacher_user})()})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        course = serializer.save()
        initial_slug = course.slug
        self.assertEqual(initial_slug, "physics-basics")

        # 2. Update with same name - slug MUST NOT change to 'physics-basics-2'
        update_serializer = CourseWriteSerializer(
            course,
            data={"name": "Physics Basics", "description": "Updated description"},
            partial=True,
            context={"request": type("Req", (), {"user": self.teacher_user})()},
        )
        self.assertTrue(update_serializer.is_valid(), update_serializer.errors)
        updated_course = update_serializer.save()
        self.assertEqual(updated_course.slug, "physics-basics")

        # 3. Update without name field (only description) - slug MUST NOT change
        update_serializer2 = CourseWriteSerializer(
            updated_course,
            data={"description": "Another description"},
            partial=True,
            context={"request": type("Req", (), {"user": self.teacher_user})()},
        )
        self.assertTrue(update_serializer2.is_valid(), update_serializer2.errors)
        updated_course2 = update_serializer2.save()
        self.assertEqual(updated_course2.slug, "physics-basics")

        # 4. Update with a new name - slug updates cleanly
        update_serializer3 = CourseWriteSerializer(
            updated_course2,
            data={"name": "Physics Advanced"},
            partial=True,
            context={"request": type("Req", (), {"user": self.teacher_user})()},
        )
        self.assertTrue(update_serializer3.is_valid(), update_serializer3.errors)
        updated_course3 = update_serializer3.save()
        self.assertEqual(updated_course3.slug, "physics-advanced")

    def test_course_unicode_slug_generation(self):
        from apps.courses.serializers import CourseWriteSerializer

        serializer = CourseWriteSerializer(data={
            "name": "পদার্থবিজ্ঞান ১ম পত্র",
            "category": self.category.id,
            "subcategory": self.subcategory.id,
            "regular_price": "500.00",
            "teachers": [self.teacher_profile.id],
        }, context={"request": type("Req", (), {"user": self.teacher_user})()})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        course = serializer.save()
        from django.utils.text import slugify
        self.assertNotEqual(course.slug, "course")
        self.assertEqual(course.slug, slugify("পদার্থবিজ্ঞান ১ম পত্র", allow_unicode=True))

    def test_query_param_type_resolves_course_bundle_slug_conflict(self):
        from apps.courses.models import Bundle

        # Create both a Course and a Bundle sharing the EXACT same slug 'shared-slug'
        shared_slug = "shared-slug"
        course = Course.objects.create(
            name="Shared Course",
            slug=shared_slug,
            subcategory=self.subcategory,
            teacher=self.teacher_profile,
            is_published=True,
            price=100,
        )
        bundle = Bundle.objects.create(
            name="Shared Bundle",
            slug=shared_slug,
            category=self.category,
            subcategory=self.subcategory,
            is_published=True,
            discounted_price=150,
        )

        # 1. Without ?type=, defaults to fallback (Course)
        resp_fallback = self.client.get(f"/api/student/courses/{shared_slug}/")
        self.assertEqual(resp_fallback.status_code, 200)
        self.assertEqual(resp_fallback.data["data"]["type"], "course")
        self.assertEqual(resp_fallback.data["data"]["course"]["id"], course.id)

        # 2. With ?type=bundle, returns the Bundle (NO LONGER SHADOWED!)
        resp_bundle = self.client.get(f"/api/student/courses/{shared_slug}/?type=bundle")
        self.assertEqual(resp_bundle.status_code, 200)
        self.assertEqual(resp_bundle.data["data"]["type"], "bundle")
        self.assertEqual(resp_bundle.data["data"]["bundle"]["id"], bundle.id)

        # 3. With ?type=course, returns the Course
        resp_course = self.client.get(f"/api/student/courses/{shared_slug}/?type=course")
        self.assertEqual(resp_course.status_code, 200)
        self.assertEqual(resp_course.data["data"]["type"], "course")
        self.assertEqual(resp_course.data["data"]["course"]["id"], course.id)

        # 4. Purchase Info: Student can get purchase info for Bundle via ?type=bundle
        self.client.force_authenticate(user=self.teacher_user)
        resp_purchase_bundle = self.client.get(f"/api/student/courses/{shared_slug}/purchase/?type=bundle")
        self.assertEqual(resp_purchase_bundle.status_code, 200)
        self.assertEqual(resp_purchase_bundle.data["data"]["type"], "bundle")
        self.assertEqual(resp_purchase_bundle.data["data"]["bundle"]["id"], bundle.id)

        # 5. Purchase Info: Student can get purchase info for Course via ?type=course
        resp_purchase_course = self.client.get(f"/api/student/courses/{shared_slug}/purchase/?type=course")
        self.assertEqual(resp_purchase_course.status_code, 200)
        self.assertEqual(resp_purchase_course.data["data"]["type"], "course")
        self.assertEqual(resp_purchase_course.data["data"]["course"]["id"], course.id)
