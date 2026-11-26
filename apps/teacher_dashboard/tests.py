from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.authentication.models import User, UserRole
from apps.courses.models import Category, Course, Subcategory
from apps.payments.models import (
    CourseEnrollment,
    EnrollmentStatus,
    PaymentSubmission,
    PaymentSubmissionStatus,
)
from apps.teacher_dashboard.views import build_row_1_financial


class EarningsCategoriesTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.student = User.objects.create_user(
            email="earnings_student@example.com",
            password="Password123!",
            role=UserRole.STUDENT,
            is_active=True,
        )
        self.category = Category.objects.create(name="SSC", slug="ssc")
        self.subcategory = Subcategory.objects.create(
            category=self.category, name="Science", slug="science"
        )
        self.course_1 = Course.objects.create(
            name="Physics 101",
            slug="physics-101",
            subcategory=self.subcategory,
            regular_price=Decimal("5500.00"),
            price=Decimal("5500.00"),
            is_published=True,
        )
        self.course_2 = Course.objects.create(
            name="Chemistry 101",
            slug="chemistry-101",
            subcategory=self.subcategory,
            regular_price=Decimal("150.00"),
            price=Decimal("150.00"),
            is_published=True,
        )
        self.course_3 = Course.objects.create(
            name="Math 101",
            slug="math-101",
            subcategory=self.subcategory,
            regular_price=Decimal("100.00"),
            price=Decimal("100.00"),
            is_published=True,
        )

    def _get_categories_map(self):
        req = Request(self.factory.get("/api/teacher/dashboard/financial/"))
        data = build_row_1_financial(req, timezone.now())
        return data, {item["method"]: item for item in data["earnings_categories"]}

    def test_empty_earnings_returns_zero_for_standard_methods(self):
        data, cat_map = self._get_categories_map()
        self.assertEqual(data["total_earnings"]["value"], 0.0)
        self.assertEqual(list(cat_map.keys()), ["bkash", "rocket", "nagad", "bank"])
        for item in cat_map.values():
            self.assertEqual(item["amount"], 0.0)
            self.assertEqual(item["percentage"], 0.0)

    def test_aggregates_case_variants_and_aliases_without_overwriting(self):
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_1,
            payment_method="bkash",
            transaction_id="TRX1",
            amount=Decimal("120.00"),
            status=PaymentSubmissionStatus.APPROVED,
        )
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_2,
            payment_method=" bKash ",
            transaction_id="TRX2",
            amount=Decimal("129.99"),
            status=PaymentSubmissionStatus.APPROVED,
        )
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_3,
            payment_method="Nagad",
            transaction_id="TRX3",
            amount=Decimal("100.00"),
            status=PaymentSubmissionStatus.APPROVED,
        )
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_3,
            payment_method="nogod",
            transaction_id="TRX4",
            amount=Decimal("50.00"),
            status=PaymentSubmissionStatus.APPROVED,
        )
        # Pending and rejected payments must be ignored
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_1,
            payment_method="bank",
            transaction_id="TRX5",
            amount=Decimal("500.00"),
            status=PaymentSubmissionStatus.PENDING,
        )

        data, cat_map = self._get_categories_map()
        self.assertEqual(data["total_earnings"]["value"], 399.99)
        self.assertEqual(list(cat_map.keys()), ["bkash", "rocket", "nagad", "bank"])
        self.assertEqual(cat_map["bkash"]["amount"], 249.99)
        self.assertEqual(cat_map["bkash"]["percentage"], 62.5)
        self.assertEqual(cat_map["nagad"]["amount"], 150.0)
        self.assertEqual(cat_map["nagad"]["percentage"], 37.5)
        self.assertEqual(cat_map["rocket"]["amount"], 0.0)
        self.assertEqual(cat_map["bank"]["amount"], 0.0)

    def test_enrollment_fallback_keeps_only_four_standard_categories(self):
        CourseEnrollment.objects.create(
            user=self.student,
            course=self.course_1,
            status=EnrollmentStatus.ACTIVE,
        )

        data, cat_map = self._get_categories_map()
        self.assertEqual(data["total_earnings"]["value"], 5500.0)
        self.assertEqual(list(cat_map.keys()), ["bkash", "rocket", "nagad", "bank"])
        for item in cat_map.values():
            self.assertEqual(item["amount"], 0.0)
            self.assertEqual(item["percentage"], 0.0)

    def test_unrecognized_method_excluded_and_alias_mapped_within_four_categories(self):
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_1,
            payment_method="cash",
            transaction_id="TRX_CASH",
            amount=Decimal("300.00"),
            status=PaymentSubmissionStatus.APPROVED,
        )
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_2,
            payment_method="Bank Transfer",
            transaction_id="TRX_BANK",
            amount=Decimal("100.00"),
            status=PaymentSubmissionStatus.APPROVED,
        )

        data, cat_map = self._get_categories_map()
        self.assertEqual(data["total_earnings"]["value"], 400.0)
        self.assertEqual(list(cat_map.keys()), ["bkash", "rocket", "nagad", "bank"])
        self.assertEqual(cat_map["bank"]["amount"], 100.0)
        self.assertEqual(cat_map["bank"]["percentage"], 100.0)

    def test_bengali_payment_methods_mapped_correctly(self):
        for idx in range(7):
            PaymentSubmission.objects.create(
                user=self.student,
                course=self.course_1,
                payment_method="বিকাশ",
                transaction_id=f"TRX_BN_BKASH_{idx}",
                amount=Decimal("500.00"),
                status=PaymentSubmissionStatus.APPROVED,
            )
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_2,
            payment_method="নগদ",
            transaction_id="TRX_BN_NAGAD",
            amount=Decimal("500.00"),
            status=PaymentSubmissionStatus.APPROVED,
        )
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_3,
            payment_method="রকেট",
            transaction_id="TRX_BN_ROCKET",
            amount=Decimal("500.00"),
            status=PaymentSubmissionStatus.APPROVED,
        )
        PaymentSubmission.objects.create(
            user=self.student,
            course=self.course_3,
            payment_method="ব্যাংক ট্রান্সফার",
            transaction_id="TRX_BN_BANK",
            amount=Decimal("500.00"),
            status=PaymentSubmissionStatus.APPROVED,
        )

        data, cat_map = self._get_categories_map()
        self.assertEqual(data["total_earnings"]["value"], 5000.0)
        self.assertEqual(cat_map["bkash"]["amount"], 3500.0)
        self.assertEqual(cat_map["bkash"]["percentage"], 70.0)
        self.assertEqual(cat_map["nagad"]["amount"], 500.0)
        self.assertEqual(cat_map["nagad"]["percentage"], 10.0)
        self.assertEqual(cat_map["rocket"]["amount"], 500.0)
        self.assertEqual(cat_map["rocket"]["percentage"], 10.0)
        self.assertEqual(cat_map["bank"]["amount"], 500.0)
        self.assertEqual(cat_map["bank"]["percentage"], 10.0)
