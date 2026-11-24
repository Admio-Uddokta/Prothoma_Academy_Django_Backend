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

    def test_bundle_discounted_price_capped_when_regular_price_drops(self):
        from apps.courses.models import Bundle, BundleCourse

        # Bundle with 2 courses of 1000 each = 2000 regular price, discounted price = 1500
        course1 = Course.objects.create(
            name="Bundle C1", subcategory=self.subcategory, teacher=self.teacher_profile,
            regular_price=1000, price=1000, is_published=True,
        )
        course2 = Course.objects.create(
            name="Bundle C2", subcategory=self.subcategory, teacher=self.teacher_profile,
            regular_price=1000, price=1000, is_published=True,
        )
        bundle = Bundle.objects.create(
            name="Priced Bundle", regular_price=2000, is_published=True,
        )
        BundleCourse.objects.create(bundle=bundle, course=course1, order=0)
        BundleCourse.objects.create(bundle=bundle, course=course2, order=1)
        Bundle.objects.filter(pk=bundle.pk).update(discounted_price=1500)

        # Reprice course2 to 200 (Total regular price becomes 1200, which is < 1500)
        course2.regular_price = 200
        course2.price = 200
        course2.save()

        # Bundle regular_price should be 1200, and discounted_price should be capped to 1200
        bundle.refresh_from_db()
        self.assertEqual(bundle.regular_price, 1200)
        self.assertEqual(bundle.discounted_price, 1200)
        self.assertTrue(bundle.discounted_price <= bundle.regular_price)

    def test_bundle_rejected_payment_revokes_pending_enrollments_in_my_courses(self):
        from apps.courses.models import Bundle, BundleCourse
        from apps.payments.models import CourseEnrollment, EnrollmentStatus, PaymentSubmission, PaymentSubmissionStatus

        student = User.objects.create_user(
            email="bundle_student@example.com", password="pass", role=UserRole.STUDENT,
        )
        course = Course.objects.create(
            name="Enrolled Bundle Course", subcategory=self.subcategory, teacher=self.teacher_profile,
            price=500, is_published=True,
        )
        bundle = Bundle.objects.create(name="Enrollment Bundle", is_published=True)
        BundleCourse.objects.create(bundle=bundle, course=course)

        # Student has pending enrollment and rejected bundle payment submission
        enrollment = CourseEnrollment.objects.create(
            user=student, course=course, status=EnrollmentStatus.PENDING,
        )
        PaymentSubmission.objects.create(
            user=student, bundle=bundle, transaction_id="TRX12345678",
            status=PaymentSubmissionStatus.REJECTED,
        )

        # When student visits My Courses, auto-sync revokes the pending enrollment
        self.client.force_authenticate(user=student)
        resp = self.client.get("/api/student/courses/my-courses/")
        self.assertEqual(resp.status_code, 200)

        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, EnrollmentStatus.REVOKED)

    def test_free_bundle_enrollment(self):
        from apps.courses.models import Bundle, BundleCourse
        from apps.payments.models import CourseEnrollment, EnrollmentStatus

        student = User.objects.create_user(
            email="free_bundle_student@example.com", password="pass", role=UserRole.STUDENT,
        )
        course1 = Course.objects.create(
            name="Free C1", subcategory=self.subcategory, teacher=self.teacher_profile,
            price=0, is_published=True,
        )
        course2 = Course.objects.create(
            name="Free C2", subcategory=self.subcategory, teacher=self.teacher_profile,
            price=0, is_published=True,
        )
        bundle = Bundle.objects.create(
            name="Free Bundle", regular_price=0, discounted_price=0, is_published=True,
        )
        BundleCourse.objects.create(bundle=bundle, course=course1, order=0)
        BundleCourse.objects.create(bundle=bundle, course=course2, order=1)

        self.assertTrue(bundle.is_free)

        # Enrolling in free bundle via submit payment without transaction_id
        self.client.force_authenticate(user=student)
        resp = self.client.post(
            f"/api/student/payments/{bundle.id}/submit-payment-form/",
            {"type": "bundle"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("free", resp.data["message"].lower())

        # Verify active enrollments created for both courses in the bundle
        e1 = CourseEnrollment.objects.filter(user=student, course=course1, status=EnrollmentStatus.ACTIVE).first()
        e2 = CourseEnrollment.objects.filter(user=student, course=course2, status=EnrollmentStatus.ACTIVE).first()
        self.assertIsNotNone(e1)
        self.assertIsNotNone(e2)

    def test_no_n_plus_one_queries_in_course_and_bundle_list(self):
        from apps.courses.models import Bundle, BundleCourse
        from apps.lessons.models import Module
        from apps.mcqs.models import CourseCQ, CourseMCQ
        from django.test.utils import CaptureQueriesContext
        from django.db import connection

        # Create 5 courses with modules, MCQs, and CQs
        courses = []
        for i in range(5):
            c = Course.objects.create(
                name=f"Batch Course {i}",
                slug=f"batch-course-{i}",
                subcategory=self.subcategory,
                teacher=self.teacher_profile,
                is_published=True,
                price=500,
            )
            m1 = Module.objects.create(course=c, title=f"Module 1 for {i}", is_published=True)
            m2 = Module.objects.create(course=c, title=f"Module 2 for {i}", is_published=True)
            CourseMCQ.objects.create(module=m1, title=f"MCQ for {i}", is_published=True)
            CourseCQ.objects.create(module=m2, title=f"CQ for {i}", is_published=True)
            courses.append(c)

        # Create 3 bundles
        for i in range(3):
            b = Bundle.objects.create(
                name=f"Batch Bundle {i}",
                slug=f"batch-bundle-{i}",
                category=self.category,
                subcategory=self.subcategory,
                is_published=True,
                discounted_price=1000,
            )
            BundleCourse.objects.create(bundle=b, course=courses[0], order=0)
            BundleCourse.objects.create(bundle=b, course=courses[1], order=1)

        # Query the list view and capture SQL queries
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get("/api/student/courses/")

        self.assertEqual(response.status_code, 200)
        # Without optimization: 5 courses * (1 modules.count + 1 mcq.count + 1 cq.count) + 3 bundles * (total_courses.count + get_category + get_subcategory) = 25+ queries!
        # With optimization: constant number of queries (<= 10 queries total regardless of item count)
        query_count = len(ctx.captured_queries)
        self.assertLessEqual(query_count, 10, f"Query count too high ({query_count}), possible N+1 query issue.")

        # Verify accurate counts in response data
        course_items = response.data["data"]["courses"]
        sample_course = next(item for item in course_items if item["slug"] == "batch-course-0")
        self.assertEqual(sample_course["modules_count"], 2)
        self.assertEqual(sample_course["mcq_count"], 1)
        self.assertEqual(sample_course["cq_count"], 1)

        bundle_items = response.data["data"]["bundles"]
        sample_bundle = next(item for item in bundle_items if item["slug"] == "batch-bundle-0")
        self.assertEqual(sample_bundle["total_courses_count"], 2)

    def test_course_price_sync_with_effective_price(self):
        # 1. When regular_price is set, price syncs to regular_price
        c = Course(
            name="Sync Test Course",
            subcategory=self.subcategory,
            regular_price=800,
        )
        c.save()
        self.assertEqual(c.price, 800)

        # 2. When discounted_price is set, price syncs to discounted_price
        c.discounted_price = 500
        c.save()
        self.assertEqual(c.price, 500)

        # 3. When discounted_price is cleared, price syncs back to regular_price
        c.discounted_price = None
        c.save()
        self.assertEqual(c.price, 800)

    def test_enrollment_count_auto_updates(self):
        from apps.payments.models import CourseEnrollment, EnrollmentStatus

        course = Course.objects.create(
            name="Enrollment Count Course",
            subcategory=self.subcategory,
            price=100,
        )
        self.assertEqual(course.enrollment_count, 0)

        user1 = User.objects.create_user(email="ec_user1@example.com", password="pass")
        user2 = User.objects.create_user(email="ec_user2@example.com", password="pass")

        # 1. Active enrollment increments count
        e1 = CourseEnrollment.objects.create(user=user1, course=course, status=EnrollmentStatus.ACTIVE)
        course.refresh_from_db()
        self.assertEqual(course.enrollment_count, 1)

        # 2. Second active enrollment increments count to 2
        e2 = CourseEnrollment.objects.create(user=user2, course=course, status=EnrollmentStatus.ACTIVE)
        course.refresh_from_db()
        self.assertEqual(course.enrollment_count, 2)

        # 3. Revoking one enrollment decrements count to 1
        e2.status = EnrollmentStatus.REVOKED
        e2.save()
        course.refresh_from_db()
        self.assertEqual(course.enrollment_count, 1)

        # 4. Deleting enrollment decrements count to 0
        e1.delete()
        course.refresh_from_db()
        self.assertEqual(course.enrollment_count, 0)

    def test_admin_course_create_requires_explicit_teacher(self):
        from apps.courses.serializers import CourseWriteSerializer

        admin_user = User.objects.create_user(
            email="admin_creator@example.com",
            password="pass",
            role=UserRole.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
        )

        # Admin tries to create course without assigning teachers
        serializer = CourseWriteSerializer(
            data={
                "name": "Admin Course No Teacher",
                "category": self.category.id,
                "subcategory": self.subcategory.id,
                "regular_price": "500.00",
            },
            context={"request": type("Req", (), {"user": admin_user})()},
        )
        # Must fail with validation error asking for teacher selection instead of silently assigning a random teacher
        self.assertFalse(serializer.is_valid())
        self.assertIn("teachers", serializer.errors)
