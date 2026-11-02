from decimal import Decimal
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole
from apps.courses.models import Category, Course, Subcategory
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.teacher_dashboard.models import TeacherProfile


class OperationsEndpointsTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin_user = User.objects.create_user(
            email="operations_admin@prothoma.com",
            phone_number="01799990002",
            password="Password123!",
            role=UserRole.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
            is_active=True,
        )
        self.client.force_authenticate(user=self.admin_user)

        self.student_user = User.objects.create_user(
            email="student_test@prothoma.com",
            phone_number="01320392023",
            password="Password123!",
            role=UserRole.STUDENT,
            is_active=True,
        )

        self.teacher_user = User.objects.create_user(
            email="teacher_test@prothoma.com",
            phone_number="01711112222",
            password="Password123!",
            role=UserRole.TEACHER,
            is_active=True,
        )
        self.teacher_profile = (
            getattr(self.teacher_user, "teacher_profile", None)
            or TeacherProfile.objects.filter(user=self.teacher_user).first()
            or TeacherProfile.objects.create(user=self.teacher_user, full_name="Test Teacher")
        )

        self.category = Category.objects.create(name="HSC", slug="hsc")
        self.subcategory = Subcategory.objects.create(category=self.category, name="HSC 2027", slug="hsc-2027")
        self.course = Course.objects.create(
            name="Bangla 1st Paper",
            slug="bangla-1st-paper",
            subcategory=self.subcategory,
            teacher=self.teacher_profile,
            price=Decimal("2400.00"),
            is_published=True,
        )

        self.submission = PaymentSubmission.objects.create(
            user=self.student_user,
            course=self.course,
            payment_method="bkash",
            transaction_id="ahdnsll3r3rn",
            bkash_phone_number="01320392023",
            amount=Decimal("2400.00"),
            status=PaymentSubmissionStatus.PENDING,
        )

    def test_operations_payments_list_endpoint(self):
        response = self.client.get("/api/operations/payments/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        self.assertIn("pagination", response.data)
        self.assertEqual(len(response.data["data"]), 1)
        item = response.data["data"][0]
        self.assertEqual(item["id"], self.submission.id)
        self.assertEqual(item["course_name"], "Bangla 1st Paper")
        self.assertEqual(item["category_name"], "HSC")
        self.assertEqual(item["subcategory_name"], "HSC 2027")
        self.assertEqual(item["payment_method"], "bkash")
        self.assertEqual(item["payment_from"], "01320392023")
        self.assertEqual(item["transaction_id"], "ahdnsll3r3rn")
        self.assertEqual(item["status"], PaymentSubmissionStatus.PENDING)

    def test_operations_payments_stats_endpoint(self):
        response = self.client.get("/api/operations/payments/stats/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        stats = response.data.get("data", response.data)
        self.assertIn("total_payments", stats)
        self.assertIn("pending_payments", stats)
        self.assertIn("approved_payments", stats)
        self.assertIn("rejected_payments", stats)
        self.assertEqual(stats["total_payments"]["count"], 1)
        self.assertEqual(stats["pending_payments"]["count"], 1)
        self.assertEqual(stats["approved_payments"]["count"], 0)
        self.assertEqual(stats["rejected_payments"]["count"], 0)

    def test_operations_payment_detail_view(self):
        response = self.client.get(f"/api/operations/payments/{self.submission.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["data"]["id"], self.submission.id)
        self.assertEqual(response.data["data"]["transaction_id"], "ahdnsll3r3rn")

    def test_operations_payment_approve_flow(self):
        # Test direct approve endpoint
        response = self.client.post(f"/api/operations/payments/{self.submission.id}/approve/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, PaymentSubmissionStatus.APPROVED)
        self.assertEqual(self.submission.reviewed_by, self.admin_user)
        self.assertIsNotNone(self.submission.reviewed_at)

        # Verify CourseEnrollment is automatically created and ACTIVE
        enrollment = CourseEnrollment.objects.get(user=self.student_user, course=self.course)
        self.assertEqual(enrollment.status, EnrollmentStatus.ACTIVE)

    def test_operations_payment_reject_flow(self):
        # Test direct reject endpoint with reason
        reason = "Transaction ID did not match bank record."
        response = self.client.post(
            f"/api/operations/payments/{self.submission.id}/reject/",
            {"rejection_reason": reason},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, PaymentSubmissionStatus.REJECTED)
        self.assertEqual(self.submission.rejection_reason, reason)
        self.assertEqual(self.submission.reviewed_by, self.admin_user)

    def test_cannot_modify_already_reviewed_submission(self):
        # 1. Approve first
        res = self.client.post(f"/api/operations/payments/{self.submission.id}/approve/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        # 2. Try to re-approve -> Should fail (400)
        re_approve_res = self.client.post(f"/api/operations/payments/{self.submission.id}/approve/")
        self.assertEqual(re_approve_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Try to reject an already approved submission -> Should fail (400)
        reject_res = self.client.post(
            f"/api/operations/payments/{self.submission.id}/reject/",
            {"rejection_reason": "Change my mind"},
        )
        self.assertEqual(reject_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reject_without_reason_fails(self):
        # Rejection reason is required
        response = self.client.post(
            f"/api/operations/payments/{self.submission.id}/reject/",
            {"rejection_reason": ""},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_operations_payment_search_and_filter(self):
        # Filter by status
        res = self.client.get("/api/operations/payments/?status=pending")
        self.assertEqual(len(res.data["data"]), 1)

        res_approved = self.client.get("/api/operations/payments/?status=approved")
        self.assertEqual(len(res_approved.data["data"]), 0)

        # Search by transaction ID
        res_search = self.client.get("/api/operations/payments/?search=ahdnsll3r3rn")
        self.assertEqual(len(res_search.data["data"]), 1)

        # Search by nonexistent
        res_none = self.client.get("/api/operations/payments/?search=nonexistent_trx")
        self.assertEqual(len(res_none.data["data"]), 0)

    def test_operations_enrollments_list_and_create(self):
        # Create manual enrollment
        response = self.client.post("/api/operations/enrollments/", {
            "user_id": self.student_user.id,
            "course_id": self.course.id,
            "enrollment_reason": "Special scholarship enrollment",
            "payment_method": "cash",
            "payment_amount": "2400.00",
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("data", response.data)
        enrollment_id = response.data["data"]["id"]
        self.assertEqual(response.data["data"]["user"], self.student_user.id)
        self.assertEqual(response.data["data"]["status"], EnrollmentStatus.ACTIVE)
        self.assertEqual(response.data["data"]["course_name"], "Bangla 1st Paper")
        self.assertEqual(response.data["data"]["category_name"], "HSC")

        # List enrollments
        list_res = self.client.get("/api/operations/enrollments/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(list_res.data["data"]), 1)

        # Filter by status
        list_active = self.client.get("/api/operations/enrollments/?status=active")
        self.assertEqual(list_active.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_active.data["data"]), 1)

        # Search by student email
        search_res = self.client.get(f"/api/operations/enrollments/?search={self.student_user.email}")
        self.assertEqual(search_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(search_res.data["data"]), 1)

    def test_operations_enrollment_stats(self):
        # Create an enrollment
        CourseEnrollment.objects.create(
            user=self.student_user,
            course=self.course,
            status=EnrollmentStatus.ACTIVE,
            granted_by=self.admin_user,
        )
        response = self.client.get("/api/operations/enrollments/stats/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        stats = response.data.get("data", response.data)
        self.assertIn("total_enrollments", stats)
        self.assertIn("active_enrollments", stats)
        self.assertIn("pending_enrollments", stats)
        self.assertIn("revoked_enrollments", stats)
        self.assertEqual(stats["total_enrollments"]["count"], 1)
        self.assertEqual(stats["active_enrollments"]["count"], 1)

    def test_operations_enrollment_activate_and_revoke(self):
        enrollment = CourseEnrollment.objects.create(
            user=self.student_user,
            course=self.course,
            status=EnrollmentStatus.PENDING,
            granted_by=self.admin_user,
        )

        # Direct Activate
        act_res = self.client.post(f"/api/operations/enrollments/{enrollment.id}/activate/")
        self.assertEqual(act_res.status_code, status.HTTP_200_OK)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, EnrollmentStatus.ACTIVE)

        # Direct Revoke
        rev_res = self.client.post(f"/api/operations/enrollments/{enrollment.id}/revoke/")
        self.assertEqual(rev_res.status_code, status.HTTP_200_OK)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, EnrollmentStatus.REVOKED)

        # PATCH endpoint
        patch_res = self.client.patch(
            f"/api/operations/enrollments/{enrollment.id}/",
            {"status": "active"},
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, EnrollmentStatus.ACTIVE)

    def test_operations_student_search(self):
        response = self.client.get("/api/operations/students/search/?search=student_test")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        self.assertEqual(len(response.data["data"]), 1)
        student_data = response.data["data"][0]
        self.assertEqual(student_data["email"], "student_test@prothoma.com")
        self.assertEqual(student_data["user_id"], self.student_user.id)

    def test_operations_course_lookup(self):
        response = self.client.get(f"/api/operations/courses/lookup/?category_id={self.category.id}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        data = response.data["data"]
        courses_list = data["courses"] if isinstance(data, dict) and "courses" in data else data
        self.assertEqual(len(courses_list), 1)
        course_data = courses_list[0]
        self.assertEqual(course_data["name"], "Bangla 1st Paper")
        category_name = course_data.get("category_name") or (course_data.get("category") or {}).get("name")
        self.assertEqual(category_name, "HSC")

