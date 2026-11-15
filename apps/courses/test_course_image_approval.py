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
