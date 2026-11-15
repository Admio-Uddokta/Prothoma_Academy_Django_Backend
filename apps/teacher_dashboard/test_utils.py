from django.test import RequestFactory, TestCase
from rest_framework import status

from apps.authentication.models import User, UserRole
from apps.teacher_dashboard.models import TeacherProfile
from apps.teacher_dashboard.utils import (
    _copy_request_data,
    calculate_trend,
    get_teacher_profile_or_404,
)


class TeacherGuardHelperTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.teacher_user = User.objects.create_user(
            email="guard_teacher@example.com",
            password="password",
            role=UserRole.TEACHER,
            is_active=True,
        )
        self.teacher_profile, _ = TeacherProfile.objects.update_or_create(
            user=self.teacher_user,
            defaults={"full_name": "Guard Teacher"},
        )
        self.staff_user = User.objects.create_user(
            email="guard_staff@example.com",
            password="password",
            role=UserRole.ADMIN,
            is_staff=True,
            is_active=True,
        )
        self.student_user = User.objects.create_user(
            email="guard_student@example.com",
            password="password",
            role=UserRole.STUDENT,
            is_active=True,
        )

    def test_teacher_user_returns_profile(self):
        req = self.factory.get("/")
        req.user = self.teacher_user
        profile, err = get_teacher_profile_or_404(req)
        self.assertIsNone(err)
        self.assertEqual(profile, self.teacher_profile)

    def test_staff_user_without_profile_returns_none_err(self):
        req = self.factory.get("/")
        req.user = self.staff_user
        profile, err = get_teacher_profile_or_404(req)
        self.assertIsNone(err)
        self.assertIsNone(profile)

    def test_student_user_returns_404_error(self):
        req = self.factory.get("/")
        req.user = self.student_user
        profile, err = get_teacher_profile_or_404(req)
        self.assertIsNone(profile)
        self.assertIsNotNone(err)
        self.assertEqual(err.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(err.data.get("message"), "Teacher profile not found.")

    def test_student_user_returns_api_response_404(self):
        req = self.factory.get("/")
        req.user = self.student_user
        profile, err = get_teacher_profile_or_404(req, use_api_response=True)
        self.assertIsNone(profile)
        self.assertIsNotNone(err)
        self.assertEqual(err.status_code, status.HTTP_404_NOT_FOUND)
        self.assertIn("message", err.data)

    def test_copy_request_data(self):
        data = {"title": "Test", "order": "1"}
        copied = _copy_request_data(data)
        self.assertEqual(copied["title"], "Test")

    def test_calculate_trend_positive(self):
        trend = calculate_trend(150, 100, decimal_places=2, zero_prefix="+")
        self.assertEqual(trend, "+50.00%")

    def test_calculate_trend_negative(self):
        trend = calculate_trend(80, 100, decimal_places=2, zero_prefix="+")
        self.assertEqual(trend, "-20.00%")

    def test_calculate_trend_zero_prev(self):
        trend_pos = calculate_trend(50, 0, decimal_places=1)
        self.assertEqual(trend_pos, "+100.0%")
        trend_zero = calculate_trend(0, 0, decimal_places=1)
        self.assertEqual(trend_zero, "0.0%")
