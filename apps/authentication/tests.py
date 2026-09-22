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

# Create your tests here.
