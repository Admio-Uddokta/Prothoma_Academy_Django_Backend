from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from apps.authentication.models import OTP, User, UserRole
from apps.student_dashboard.models import StudentProfile


class StudentContactVerificationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="student@example.com",
            phone_number="01700000000",
            password="test-password",
            role=UserRole.STUDENT,
            is_active=True,
        )
        StudentProfile.objects.create(user=self.user, full_name="Student")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_profile_cannot_change_an_existing_phone_number(self):
        response = self.client.put(
            "/api/student/profile/",
            {"phone_number": "01800000000"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone_number, "01700000000")

    def test_profile_can_update_student_specific_fields(self):
        response = self.client.put(
            "/api/student/profile/",
            {
                "address": "Dhaka",
                "student_institution": "Dhaka College",
                "student_level": "HSC",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        profile = StudentProfile.objects.get(user=self.user)
        self.assertEqual(profile.address, "Dhaka")
        self.assertEqual(profile.student_institution, "Dhaka College")
        self.assertEqual(profile.student_level, "HSC")

    @patch("apps.authentication.views.send_otp_sms", return_value=True)
    def test_missing_phone_is_saved_only_after_otp_verification(self, send_otp_sms):
        self.user.phone_number = ""
        self.user.save(update_fields=["phone_number"])

        response = self.client.post(
            "/api/student/contact-otp/",
            {"field": "phone_number", "value": "01800000000"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone_number, "")
        otp = OTP.objects.get(user=self.user, is_used=False)
        self.assertEqual(otp.pending_contact, "01800000000")
        send_otp_sms.assert_called_once()

        response = self.client.post(
            "/api/student/contact-otp/",
            {"action": "verify", "field": "phone_number", "otp": otp.code},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone_number, "01800000000")

from apps.teacher_dashboard.models import TeacherProfile


class TeacherContactUpdateSecurityTests(TestCase):
    def setUp(self):
        self.teacher_user = User.objects.create_user(
            email="teacher@example.com",
            phone_number="01711111111",
            password="secure-password-123",
            role=UserRole.TEACHER,
            is_active=True,
            is_verified=True,
        )
        self.profile, _ = TeacherProfile.objects.update_or_create(
            user=self.teacher_user,
            defaults={
                "full_name": "Teacher One",
                "phone_number": "01711111111",
            },
        )
        self.client = APIClient()
        self.client.force_authenticate(self.teacher_user)

    def test_update_profile_non_sensitive_fields_without_password(self):
        response = self.client.put(
            "/api/teacher/update-profile/",
            {"bio": "New teacher bio", "quote": "Knowledge is power"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.bio, "New teacher bio")
        self.assertEqual(self.profile.quote, "Knowledge is power")

    def test_update_email_or_phone_fails_without_password(self):
        response = self.client.put(
            "/api/teacher/update-profile/",
            {"email": "new_teacher@example.com"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("current_password", response.data)

    def test_update_email_or_phone_fails_with_wrong_password(self):
        response = self.client.put(
            "/api/teacher/update-profile/",
            {
                "phone_number": "01999999999",
                "current_password": "wrong-password",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("current_password", response.data)

    def test_update_email_and_phone_succeeds_with_correct_password(self):
        response = self.client.put(
            "/api/teacher/update-profile/",
            {
                "email": "updated_teacher@example.com",
                "phone_number": "01988888888",
                "current_password": "secure-password-123",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.teacher_user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.teacher_user.email, "updated_teacher@example.com")
        self.assertEqual(self.teacher_user.phone_number, "01988888888")
        self.assertEqual(self.profile.phone_number, "01988888888")

    @patch("apps.authentication.views.send_security_otp_email", return_value=True)
    def test_google_user_without_password_uses_otp_flow(self, mock_send_email):
        # Set unusable password (mimicking Google OAuth account)
        self.teacher_user.set_unusable_password()
        self.teacher_user.save()
        self.assertFalse(self.teacher_user.has_usable_password())

        # Attempt to change email without OTP should fail
        response = self.client.put(
            "/api/teacher/update-profile/",
            {"email": "google_new@example.com"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("current_email_otp", response.data)

        # Request security OTP
        otp_resp = self.client.post("/api/teacher/send-security-otp/", format="json")
        self.assertEqual(otp_resp.status_code, 200)
        mock_send_email.assert_called_once()

        otp = OTP.objects.get(user=self.teacher_user, is_used=False)

        # Submit change with the OTP
        update_resp = self.client.put(
            "/api/teacher/update-profile/",
            {
                "email": "google_new@example.com",
                "current_email_otp": otp.code,
            },
            format="json",
        )
        self.assertEqual(update_resp.status_code, 200)
        self.teacher_user.refresh_from_db()
        self.assertEqual(self.teacher_user.email, "google_new@example.com")
        otp.refresh_from_db()
        self.assertTrue(otp.is_used)

    @patch("apps.authentication.views.send_otp_sms", return_value=True)
    def test_teacher_without_email_sends_security_otp_to_phone(self, mock_send_sms):
        self.teacher_user.email = None
        self.teacher_user.phone_number = "01711111111"
        self.teacher_user.set_unusable_password()
        self.teacher_user.save()

        otp_resp = self.client.post("/api/teacher/send-security-otp/", format="json")
        self.assertEqual(otp_resp.status_code, 200)
        self.assertEqual(otp_resp.data.get("channel"), "sms")
        self.assertEqual(otp_resp.data.get("phone_number"), "01711111111")
        mock_send_sms.assert_called_once()

        otp = OTP.objects.get(user=self.teacher_user, is_used=False)
        self.assertEqual(otp.channel, OTP.CHANNEL_SMS)

        # Updating profile with this SMS OTP should succeed
        update_resp = self.client.put(
            "/api/teacher/update-profile/",
            {
                "email": "added_email@example.com",
                "current_otp": otp.code,
            },
            format="json",
        )
        self.assertEqual(update_resp.status_code, 200)
        self.teacher_user.refresh_from_db()
        self.assertEqual(self.teacher_user.email, "added_email@example.com")
        otp.refresh_from_db()
        self.assertTrue(otp.is_used)

    def test_teacher_without_email_and_without_phone_returns_400(self):
        self.teacher_user.email = None
        self.teacher_user.phone_number = ""
        self.teacher_user.save()
        self.profile.phone_number = ""
        self.profile.save()
        self.teacher_user.refresh_from_db()
        self.client.force_authenticate(self.teacher_user)

        response = self.client.post("/api/teacher/send-security-otp/", format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("No email address or phone number found", response.data.get("message", ""))

