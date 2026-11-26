from unittest.mock import patch
from django.test import TestCase
from rest_framework.test import APIClient

from apps.authentication.models import OTP, PasswordResetSession, User, UserRole
from apps.authentication.services import (
    change_password_service,
    forgot_password_service,
    handle_logout,
    resend_user_otp,
    reset_password_service,
    send_contact_otp_service,
    send_user_otp,
    verify_contact_otp_service,
    verify_user_otp,
)
from apps.teacher_dashboard.models import TeacherProfile


class AuthRefactorUnitTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user(
            email="test_student@example.com",
            phone_number="01712345678",
            password="old-password-123",
            role=UserRole.STUDENT,
            is_active=True,
            is_verified=True,
        )
        self.teacher = User.objects.create_user(
            email="test_teacher@example.com",
            phone_number="01812345678",
            password="teacher-password-123",
            role=UserRole.TEACHER,
            is_active=True,
            is_verified=True,
        )
        TeacherProfile.objects.update_or_create(user=self.teacher, defaults={"full_name": "Test Teacher"})
        self.client = APIClient()

    @patch("apps.authentication.services.otp_service.send_verification_email", return_value=True)
    def test_verify_user_otp_success_for_student(self, mock_email):
        # Create unverified user
        user = User.objects.create_user(
            email="unverified@example.com",
            password="password-123",
            role=UserRole.STUDENT,
            is_active=False,
            is_verified=False,
        )
        send_user_otp(user)
        otp = OTP.objects.get(user=user, is_used=False)

        ok, msg, code, data = verify_user_otp("unverified@example.com", otp.code, "register", is_teacher=False)
        self.assertTrue(ok)
        self.assertEqual(code, 200)
        self.assertIn("access_token", data)
        self.assertIn("refresh_token", data)

        user.refresh_from_db()
        self.assertTrue(user.is_verified)
        self.assertTrue(user.is_active)

    def test_verify_user_otp_invalid_code(self):
        ok, msg, code, data = verify_user_otp(self.student.email, "000000", "register", is_teacher=False)
        self.assertFalse(ok)
        self.assertEqual(code, 400)
        self.assertEqual(msg, "Invalid OTP.")

    @patch("apps.authentication.services.otp_service.send_verification_email", return_value=True)
    def test_verify_user_otp_password_reset_type(self, mock_email):
        send_user_otp(self.student, purpose="password_reset")
        otp = OTP.objects.filter(user=self.student, is_used=False).first()

        ok, msg, code, data = verify_user_otp(self.student.email, otp.code, "forgot_password", is_teacher=False)
        self.assertTrue(ok)
        self.assertEqual(code, 200)
        self.assertIn("reset_token", data)

        session = PasswordResetSession.objects.get(token=data["reset_token"])
        self.assertEqual(session.user, self.student)
        self.assertFalse(session.is_used)

    @patch("apps.authentication.services.otp_service.send_verification_email", return_value=True)
    def test_resend_user_otp(self, mock_email):
        unverified = User.objects.create_user(
            email="resend_test@example.com",
            password="password",
            role=UserRole.STUDENT,
            is_verified=False,
        )
        ok, msg, code, _ = resend_user_otp(unverified.email, "register", is_teacher=False)
        self.assertTrue(ok)
        self.assertEqual(code, 200)
        self.assertEqual(msg, "A new OTP has been sent to your contact.")

    @patch("apps.authentication.services.otp_service.forgot_password_email", return_value=True)
    def test_forgot_and_reset_password_flow(self, mock_email):
        # 1. Forgot password
        ok, msg, code, _ = forgot_password_service(self.student.email, is_teacher=False)
        self.assertTrue(ok)
        self.assertEqual(code, 200)

        otp = OTP.objects.filter(user=self.student, is_used=False).first()
        self.assertIsNotNone(otp)

        # 2. Verify OTP for password reset
        ok, msg, code, data = verify_user_otp(self.student.email, otp.code, "forgot_password", is_teacher=False)
        self.assertTrue(ok)
        reset_token = data["reset_token"]

        # 3. Reset password
        ok, msg, code, _ = reset_password_service(
            self.student.email, reset_token, "brand-new-password-123", "brand-new-password-123", is_teacher=False
        )
        self.assertTrue(ok)
        self.assertEqual(code, 200)
        self.assertEqual(msg, "Password reset successfully.")

        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("brand-new-password-123"))

    def test_change_password_service(self):
        ok, msg, code, _ = change_password_service(
            self.student,
            "old-password-123",
            "changed-password-456",
            "changed-password-456",
            is_teacher=False,
        )
        self.assertTrue(ok)
        self.assertEqual(code, 200)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("changed-password-456"))

    def test_change_password_mismatched(self):
        ok, msg, code, _ = change_password_service(
            self.student,
            "old-password-123",
            "passwordA",
            "passwordB",
            is_teacher=False,
        )
        self.assertFalse(ok)
        self.assertEqual(code, 400)
        self.assertEqual(msg, "New passwords do not match.")

    def test_change_password_wrong_current(self):
        ok, msg, code, _ = change_password_service(
            self.student,
            "wrong-password",
            "new-password-123",
            "new-password-123",
            is_teacher=False,
        )
        self.assertFalse(ok)
        self.assertEqual(code, 400)
        self.assertEqual(msg, "Current password is incorrect.")

    # ── Test Endpoints Directly ───────────────────────────────────────────────
    @patch("apps.authentication.services.otp_service.forgot_password_email", return_value=True)
    def test_student_forgot_password_endpoint(self, mock_mail):
        res = self.client.post(
            "/api/student/authentication/forgot-password/",
            {"email_or_phone": self.student.email},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("message", res.data)
        self.assertEqual(res.data["message"], "A password reset OTP has been sent to your contact.")

    @patch("apps.authentication.services.otp_service.forgot_password_email", return_value=True)
    def test_teacher_forgot_password_endpoint(self, mock_mail):
        res = self.client.post(
            "/api/teacher/authentication/forgot-password/",
            {"email_or_phone": self.teacher.email},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data.get("status"))
        self.assertEqual(res.data["message"], "A password reset OTP has been sent to your contact.")

    def test_student_change_password_endpoint(self):
        self.client.force_authenticate(user=self.student)
        res = self.client.post(
            "/api/student/authentication/change-password/",
            {
                "current_password": "old-password-123",
                "new_password": "updated-password-999",
                "confirm_password": "updated-password-999",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["message"], "Password changed successfully.")
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("updated-password-999"))

    def test_teacher_change_password_endpoint(self):
        self.client.force_authenticate(user=self.teacher)
        res = self.client.post(
            "/api/teacher/authentication/settings/change-password/",
            {
                "current_password": "teacher-password-123",
                "new_password": "new-teacher-password-888",
                "confirm_password": "new-teacher-password-888",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data.get("status"))
        self.assertEqual(res.data["message"], "Password updated successfully.")
        self.teacher.refresh_from_db()
        self.assertTrue(self.teacher.check_password("new-teacher-password-888"))

    @patch("apps.authentication.services.otp_service.send_verification_email", return_value=True)
    def test_student_registration_requires_otp_verification_before_login(self, mock_email):
        reg_res = self.client.post(
            "/api/student/authentication/register/",
            {
                "full_name": "New Student",
                "email_or_phone": "new_unverified_student@example.com",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
            format="json",
        )
        self.assertEqual(reg_res.status_code, 201)

        user = User.objects.get(email="new_unverified_student@example.com")
        self.assertFalse(user.is_active)
        self.assertFalse(user.is_verified)

        # Login must fail before OTP verification
        login_before = self.client.post(
            "/api/student/authentication/login/",
            {
                "email_or_phone": "new_unverified_student@example.com",
                "password": "Password123!",
            },
            format="json",
        )
        self.assertEqual(login_before.status_code, 400)
        self.assertIn("not verified", str(login_before.data).lower())

        # Verify OTP activates the student and allows login
        otp = OTP.objects.get(user=user, is_used=False)
        verify_res = self.client.post(
            "/api/student/authentication/verify-otp/",
            {
                "email_or_phone": "new_unverified_student@example.com",
                "otp": otp.code,
                "otp_type": "register",
            },
            format="json",
        )
        self.assertEqual(verify_res.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_verified)

        login_after = self.client.post(
            "/api/student/authentication/login/",
            {
                "email_or_phone": "new_unverified_student@example.com",
                "password": "Password123!",
                "force": True,
            },
            format="json",
        )
        self.assertEqual(login_after.status_code, 200)
        self.assertIn("access_token", login_after.data)

    def test_legacy_active_but_unverified_student_cannot_login(self):
        User.objects.create_user(
            email="legacy_unverified@example.com",
            password="Password123!",
            role=UserRole.STUDENT,
            is_active=True,
            is_verified=False,
        )
        res = self.client.post(
            "/api/student/authentication/login/",
            {
                "email_or_phone": "legacy_unverified@example.com",
                "password": "Password123!",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("not verified", str(res.data).lower())
