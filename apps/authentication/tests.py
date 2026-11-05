from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from apps.authentication.models import OTP, User, UserRole
from apps.monitor.models import ActivityLog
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
            "/api/student/authentication/profile/",
            {"phone_number": "01800000000"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone_number, "01700000000")

    def test_profile_can_update_student_specific_fields(self):
        response = self.client.put(
            "/api/student/authentication/profile/",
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
            "/api/student/authentication/contact-otp/",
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
            "/api/student/authentication/contact-otp/",
            {"action": "verify", "field": "phone_number", "otp": otp.code},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.phone_number, "01800000000")

from apps.teacher_dashboard.models import TeacherProfile


class TeacherProfileSecurityTests(TestCase):
    def setUp(self):
        self.teacher_user = User.objects.create_user(
            email="teacher@example.com",
            phone_number="01711111111",
            password="secure-password-123",
            role=UserRole.TEACHER,
            full_name="Teacher One",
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
            "/api/teacher/authentication/settings/profile/",
            {"bio": "New teacher bio", "quote": "Knowledge is power"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.bio, "New teacher bio")
        self.assertEqual(self.profile.quote, "Knowledge is power")

    def test_update_email_or_phone_fails_without_password(self):
        response = self.client.put(
            "/api/teacher/authentication/settings/profile/",
            {"email": "new_teacher@example.com"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("current_password", response.data)

    def test_update_email_or_phone_fails_with_wrong_password(self):
        response = self.client.put(
            "/api/teacher/authentication/settings/profile/",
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
            "/api/teacher/authentication/settings/profile/",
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


class SettingsEndpointsTestCase(TestCase):
    """
    Tests for unified Settings endpoints (Figma: Settings - Teacher #1130:2545,
    Settings - manager/admin/superadmin #1130:2890, Settings/ Password #1130:3200).
    """

    def setUp(self):
        # Teacher User & Profile
        self.teacher_user = User.objects.create_user(
            email="settings_teacher@example.com",
            phone_number="01722222222",
            password="teacher-password-123",
            role=UserRole.TEACHER,
            full_name="Md. Jahid Hasan",
            is_active=True,
            is_verified=True,
        )
        self.teacher_profile, _ = TeacherProfile.objects.update_or_create(
            user=self.teacher_user,
            defaults={
                "full_name": "Md. Jahid Hasan",
                "phone_number": "01722222222",
                "teacher_institution": "Dhaka Residential Model College",
                "teacher_qualification": "M.Sc in Physics",
                "teacher_experience_years": 8,
                "teacher_subject": ["Physics", "Higher Math"],
                "bio": "Passionate physics educator",
                "quote": "Empowering students through intuitive problem solving.",
            },
        )
        self.teacher_user.refresh_from_db()

        # Manager User
        self.manager_user = User.objects.create_user(
            email="settings_manager@example.com",
            phone_number="01833333333",
            password="manager-password-123",
            role=UserRole.MANAGER,
            is_active=True,
            is_verified=True,
        )
        self.manager_user.full_name = "Tanvir Manager"
        self.manager_user.save()

        # Admin User
        self.admin_user = User.objects.create_user(
            email="settings_admin@example.com",
            phone_number="01944444444",
            password="admin-password-123",
            role=UserRole.ADMIN,
            is_staff=True,
            is_active=True,
            is_verified=True,
        )
        self.admin_user.full_name = "Admin User"
        self.admin_user.save()

        self.client = APIClient()

    def test_teacher_settings_profile_get_returns_backend_and_figma_keys(self):
        """GET /api/settings/profile/ for teacher returns backend names and Figma aliases."""
        self.client.force_authenticate(self.teacher_user)
        response = self.client.get("/api/teacher/authentication/settings/profile/")
        self.assertEqual(response.status_code, 200)
        data = response.data["data"]

        # Check native backend fields
        self.assertEqual(data["full_name"], "Md. Jahid Hasan")
        self.assertEqual(data["email"], "settings_teacher@example.com")
        self.assertEqual(data["phone_number"], "01722222222")
        self.assertEqual(data["teacher_institution"], "Dhaka Residential Model College")
        self.assertEqual(data["teacher_qualification"], "M.Sc in Physics")
        self.assertEqual(data["teacher_experience_years"], 8)
        self.assertEqual(data["teacher_subject"], ["Physics", "Higher Math"])
        self.assertEqual(data["bio"], "Passionate physics educator")
        self.assertEqual(data["quote"], "Empowering students through intuitive problem solving.")

        # Check Figma frontend aliases
        self.assertEqual(data["institution_name"], "Dhaka Residential Model College")
        self.assertEqual(data["education"], "M.Sc in Physics")
        self.assertEqual(data["experience_years"], 8)
        self.assertEqual(data["teaching_subject"], ["Physics", "Higher Math"])

    def test_teacher_settings_profile_put_using_figma_names(self):
        """PUT /api/settings/profile/ updates teacher fields via Figma alias names and logs activity."""

        self.client.force_authenticate(self.teacher_user)
        payload = {
            "full_name": "Dr. Jahid Hasan Updated",
            "institution_name": "Notre Dame College",
            "education": "Ph.D in Physics",
            "experience_years": 12,
            "teaching_subject": ["Physics", "Astronomy"],
            "bio": "Senior physics researcher and educator.",
            "quote": "Igniting young minds.",
        }
        response = self.client.put("/api/teacher/authentication/settings/profile/", payload, format="json")
        self.assertEqual(response.status_code, 200)

        self.teacher_profile.refresh_from_db()
        self.assertEqual(self.teacher_profile.full_name, "Dr. Jahid Hasan Updated")
        self.assertEqual(self.teacher_profile.teacher_institution, "Notre Dame College")
        self.assertEqual(self.teacher_profile.teacher_qualification, "Ph.D in Physics")
        self.assertEqual(self.teacher_profile.teacher_experience_years, 12)
        self.assertEqual(self.teacher_profile.teacher_subject, ["Physics", "Astronomy"])
        self.assertEqual(self.teacher_profile.bio, "Senior physics researcher and educator.")
        self.assertEqual(self.teacher_profile.quote, "Igniting young minds.")

        # Verify activity log
        log = ActivityLog.objects.filter(actor=self.teacher_user, action="profile.updated").first()
        self.assertIsNotNone(log)
        self.assertEqual(log.title, "Updated Teacher Profile")

    def test_manager_settings_profile_get_and_update(self):
        """GET & PUT /api/settings/profile/ for manager user."""
        from apps.access_management.models import ManagerProfile

        self.client.force_authenticate(self.manager_user)
        get_resp = self.client.get("/api/teacher/authentication/settings/profile/")
        self.assertEqual(get_resp.status_code, 200)
        self.assertEqual(get_resp.data["data"]["email"], "settings_manager@example.com")
        self.assertEqual(get_resp.data["data"]["role"], UserRole.MANAGER)

        put_resp = self.client.put(
            "/api/teacher/authentication/settings/profile/",
            {
                "full_name": "Tanvir Hasan Updated",
            },
            format="json",
        )
        self.assertEqual(put_resp.status_code, 200)
        self.manager_user.refresh_from_db()
        self.assertEqual(self.manager_user.full_name, "Tanvir Hasan Updated")
        mp = ManagerProfile.objects.filter(user=self.manager_user).first()
        self.assertIsNotNone(mp)
        self.assertEqual(mp.full_name, "Tanvir Hasan Updated")

    def test_teacher_profile_picture_upload(self):
        """Test uploading image via profile_picture field only."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.client.force_authenticate(self.teacher_user)
        image_content = (
            b"\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00\x05\x04\x04"
            b"\x00\x00\x00\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02\x44"
            b"\x01\x00\x3b"
        )
        uploaded_image = SimpleUploadedFile(
            "test_avatar.gif", image_content, content_type="image/gif"
        )

        resp = self.client.put(
            "/api/teacher/authentication/settings/profile/",
            {
                "profile_picture": uploaded_image,
                "bio": "Updated with picture",
            },
            format="multipart",
        )
        self.assertEqual(resp.status_code, 200)
        self.teacher_profile.refresh_from_db()
        self.assertTrue(bool(self.teacher_profile.profile_picture))
        self.assertIn("profile_picture", resp.data["data"])
        self.assertNotIn("avatar", resp.data["data"])
        self.assertNotIn("profile_picture_file", resp.data["data"])

    def test_change_password_with_figma_keys(self):
        """POST /api/settings/change-password/ with old_password & confirm_new_password."""

        self.client.force_authenticate(self.teacher_user)

        # Mismatch
        bad_resp = self.client.post(
            "/api/teacher/authentication/settings/change-password/",
            {
                "old_password": "teacher-password-123",
                "new_password": "NewSecretPassword123",
                "confirm_new_password": "WrongMismatchPassword",
            },
            format="json",
        )
        self.assertEqual(bad_resp.status_code, 400)

        # Wrong old password
        wrong_resp = self.client.post(
            "/api/teacher/authentication/settings/change-password/",
            {
                "old_password": "incorrect-password",
                "new_password": "NewSecretPassword123",
                "confirm_new_password": "NewSecretPassword123",
            },
            format="json",
        )
        self.assertEqual(wrong_resp.status_code, 400)

        # Correct password change
        good_resp = self.client.post(
            "/api/teacher/authentication/settings/change-password/",
            {
                "old_password": "teacher-password-123",
                "new_password": "NewSecretPassword123",
                "confirm_new_password": "NewSecretPassword123",
            },
            format="json",
        )
        self.assertEqual(good_resp.status_code, 200)

        # Verify password is updated on user
        self.teacher_user.refresh_from_db()
        self.assertTrue(self.teacher_user.check_password("NewSecretPassword123"))

        # Verify activity log
        log = ActivityLog.objects.filter(actor=self.teacher_user, action="security.password_changed").first()
        self.assertIsNotNone(log)
        self.assertEqual(log.title, "Changed Account Password")

    @patch("apps.authentication.views.send_verification_email", return_value=True)
    def test_settings_contact_otp_add_email(self, mock_send_email):
        """Test adding email to an account that currently has none."""
        # Create user without email
        user_no_email = User.objects.create_user(
            phone_number="01511111111",
            password="user-password-123",
            role=UserRole.TEACHER,
            full_name="No Email Teacher",
            is_active=True,
        )
        self.client.force_authenticate(user_no_email)

        # 1. Send OTP
        send_resp = self.client.post(
            "/api/teacher/authentication/settings/contact-otp/",
            {
                "action": "send",
                "field": "email",
                "value": "added_later@example.com",
            },
            format="json",
        )
        self.assertEqual(send_resp.status_code, 200)
        mock_send_email.assert_called_once()

        otp = OTP.objects.get(user=user_no_email, is_used=False)
        self.assertEqual(otp.pending_contact, "added_later@example.com")

        # 2. Verify OTP
        verify_resp = self.client.post(
            "/api/teacher/authentication/settings/contact-otp/",
            {
                "action": "verify",
                "field": "email",
                "otp": otp.code,
            },
            format="json",
        )
        self.assertEqual(verify_resp.status_code, 200)
        user_no_email.refresh_from_db()
        self.assertEqual(user_no_email.email, "added_later@example.com")
        self.assertTrue(user_no_email.is_verified)

    @patch("apps.authentication.views.send_otp_sms", return_value=True)
    def test_settings_contact_otp_add_phone_and_sync_profile(self, mock_send_sms):
        """Test adding phone number to an account and syncing with TeacherProfile."""
        # Create user without phone
        user_no_phone = User.objects.create_user(
            email="google_user@example.com",
            password="user-password-123",
            role=UserRole.TEACHER,
            full_name="Google Teacher",
            is_active=True,
        )
        profile, _ = TeacherProfile.objects.update_or_create(
            user=user_no_phone,
            defaults={"full_name": "Google Teacher", "phone_number": ""},
        )
        self.client.force_authenticate(user_no_phone)

        # 1. Send OTP
        send_resp = self.client.post(
            "/api/teacher/authentication/settings/contact-otp/",
            {
                "action": "send",
                "field": "phone_number",
                "value": "01799999999",
            },
            format="json",
        )
        self.assertEqual(send_resp.status_code, 200)
        mock_send_sms.assert_called_once()

        otp = OTP.objects.get(user=user_no_phone, is_used=False)
        self.assertEqual(otp.pending_contact, "01799999999")

        # 2. Verify OTP
        verify_resp = self.client.post(
            "/api/teacher/authentication/settings/contact-otp/",
            {
                "action": "verify",
                "field": "phone_number",
                "otp": otp.code,
            },
            format="json",
        )
        self.assertEqual(verify_resp.status_code, 200)
        user_no_phone.refresh_from_db()
        profile.refresh_from_db()
        self.assertEqual(user_no_phone.phone_number, "01799999999")
        self.assertEqual(profile.phone_number, "01799999999")

