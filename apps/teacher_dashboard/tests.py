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
from apps.student_dashboard.models import StudentProfile
from apps.teacher_dashboard.views import build_row_1_financial, build_row_2_academic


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


class StudentsCategoriesTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.hsc = Category.objects.create(name="HSC-27", slug="hsc-27")
        self.hsc_common, _ = Subcategory.objects.get_or_create(
            category=self.hsc, name="Common", defaults={"slug": "hsc-common"}
        )
        self.hsc_science, _ = Subcategory.objects.get_or_create(
            category=self.hsc, name="Science", defaults={"slug": "hsc-science"}
        )

        self.ssc = Category.objects.create(name="SSC-28", slug="ssc-28")
        self.ssc_common, _ = Subcategory.objects.get_or_create(
            category=self.ssc, name="Common", defaults={"slug": "ssc-common"}
        )

    def _get_students_categories(self):
        req = Request(self.factory.get("/api/teacher/dashboard/academic/"))
        return build_row_2_academic(req, timezone.now())["students_categories"]

    def test_percentage_calculated_over_total_students_including_blank_levels(self):
        # 2 students in HSC-27 Science
        u1 = User.objects.create_user(email="hsc1@example.com", password="pass", role=UserRole.STUDENT)
        StudentProfile.objects.create(user=u1, student_level="hsc-27", student_group="science")

        u2 = User.objects.create_user(email="hsc2@example.com", password="pass", role=UserRole.STUDENT)
        StudentProfile.objects.create(user=u2, student_level="HSC-27", student_group="Science")

        # 1 student in SSC 2028 with blank group (single-group level -> Common)
        u3 = User.objects.create_user(email="ssc1@example.com", password="pass", role=UserRole.STUDENT)
        StudentProfile.objects.create(user=u3, student_level="SSC 2028", student_group="")

        # 1 student with completely blank level and group (still part of total_students = 4)
        u4 = User.objects.create_user(email="blank@example.com", password="pass", role=UserRole.STUDENT)
        StudentProfile.objects.create(user=u4, student_level="", student_group="")

        res = self._get_students_categories()
        self.assertEqual(res["groups"], ["Common", "Science"])
        self.assertEqual(res["levels"]["HSC-27"], {"Common": 0.0, "Science": 50.0})
        self.assertEqual(res["levels"]["SSC-28"], {"Common": 25.0})

    def test_no_enrollment_fallback_when_profile_level_blank(self):
        u = User.objects.create_user(email="enrolled_ssc@example.com", password="pass", role=UserRole.STUDENT)
        StudentProfile.objects.create(user=u, student_level="", student_group="")
        course = Course.objects.create(
            name="SSC Common Course",
            slug="ssc-common-course",
            subcategory=self.ssc_common,
            is_published=True,
        )
        CourseEnrollment.objects.create(user=u, course=course, status=EnrollmentStatus.ACTIVE)

        res = self._get_students_categories()
        self.assertEqual(res["levels"]["SSC-28"], {"Common": 0.0})
