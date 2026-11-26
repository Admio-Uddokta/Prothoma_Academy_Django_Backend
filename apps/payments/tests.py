from decimal import Decimal
from django.test import TestCase
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole
from apps.courses.models import Bundle, BundleCourse, Category, Course, Subcategory
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentSubmission,
    PaymentSubmissionStatus,
)


class FreeEnrollmentPaymentSubmissionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.student = User.objects.create_user(
            email="free_pay_student@example.com",
            password="Password123!",
            role=UserRole.STUDENT,
            is_active=True,
            is_verified=True,
        )
        self.client.force_authenticate(user=self.student)

        self.category = Category.objects.create(name="SSC", slug="ssc-free")
        self.subcategory = Subcategory.objects.create(
            category=self.category, name="General", slug="general-free"
        )
        self.free_course = Course.objects.create(
            name="Free Course",
            slug="free-course",
            subcategory=self.subcategory,
            regular_price=Decimal("0.00"),
            price=Decimal("0.00"),
            is_published=True,
        )
        self.free_course_2 = Course.objects.create(
            name="Free Course 2",
            slug="free-course-2",
            subcategory=self.subcategory,
            regular_price=Decimal("0.00"),
            price=Decimal("0.00"),
            is_published=True,
        )
        self.free_bundle = Bundle.objects.create(
            name="Free Bundle",
            slug="free-bundle",
            regular_price=Decimal("0.00"),
            discounted_price=Decimal("0.00"),
            is_published=True,
        )
        BundleCourse.objects.create(bundle=self.free_bundle, course=self.free_course, order=0)
        BundleCourse.objects.create(bundle=self.free_bundle, course=self.free_course_2, order=1)

    def test_free_course_enrollment_records_payment_submission(self):
        res = self.client.post(
            f"/api/student/payments/{self.free_course.id}/submit-payment-form/",
            {"type": "course"},
            format="json",
        )
        self.assertEqual(res.status_code, 200)

        self.assertTrue(
            CourseEnrollment.objects.filter(
                user=self.student, course=self.free_course, status=EnrollmentStatus.ACTIVE
            ).exists()
        )
        sub = PaymentSubmission.objects.get(user=self.student, course=self.free_course)
        self.assertEqual(sub.payment_method, "ফ্রী")
        self.assertEqual(sub.transaction_id, "ফ্রী")
        self.assertEqual(sub.amount, Decimal("0.00"))
        self.assertEqual(sub.status, PaymentSubmissionStatus.APPROVED)
        self.assertIsNotNone(sub.reviewed_at)

        # Repeated request does not create duplicate payment rows
        res_repeat = self.client.post(
            f"/api/student/payments/{self.free_course.id}/submit-payment-form/",
            {"type": "course"},
            format="json",
        )
        self.assertEqual(res_repeat.status_code, 200)
        self.assertEqual(
            PaymentSubmission.objects.filter(user=self.student, course=self.free_course).count(),
            1,
        )

    def test_free_bundle_enrollment_records_payment_submission(self):
        res = self.client.post(
            f"/api/student/payments/{self.free_bundle.id}/submit-payment-form/",
            {"type": "bundle"},
            format="json",
        )
        self.assertEqual(res.status_code, 200)

        self.assertTrue(
            CourseEnrollment.objects.filter(
                user=self.student, course=self.free_course, status=EnrollmentStatus.ACTIVE
            ).exists()
        )
        self.assertTrue(
            CourseEnrollment.objects.filter(
                user=self.student, course=self.free_course_2, status=EnrollmentStatus.ACTIVE
            ).exists()
        )
        sub = PaymentSubmission.objects.get(user=self.student, bundle=self.free_bundle)
        self.assertEqual(sub.payment_method, "ফ্রী")
        self.assertEqual(sub.transaction_id, "ফ্রী")
        self.assertEqual(sub.amount, Decimal("0.00"))
        self.assertEqual(sub.status, PaymentSubmissionStatus.APPROVED)
        self.assertIsNotNone(sub.reviewed_at)
