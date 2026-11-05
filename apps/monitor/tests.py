from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole
from apps.monitor.models import ActivityLog
from apps.monitor.utils import log_activity, log_admin_activity


class MonitorEndpointsTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin_user = User.objects.create_user(
            email="monitor_admin@prothoma.com",
            phone_number="01799990001",
            password="Password123!",
            role=UserRole.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
            is_active=True,
        )
        self.client.force_authenticate(user=self.admin_user)

        self.student_user = User.objects.create_user(
            email="student_adiba@prothoma.com",
            phone_number="01711112222",
            password="Password123!",
            role=UserRole.STUDENT,
            is_active=True,
        )

        self.teacher_user = User.objects.create_user(
            email="teacher_nusrat@prothoma.com",
            phone_number="01811113333",
            password="Password123!",
            role=UserRole.TEACHER,
            is_active=True,
        )

        # 1. Student enrollment log (Matches Figma Row 1)
        self.log_enroll = log_activity(
            actor=self.student_user,
            actor_role="student",
            category=ActivityLog.EventCategory.ACADEMIC,
            title="Enrolled in HSC Physics",
            subtitle="Course enrollment",
            action="course.enrolled",
            resource="Courses",
            details={"course_name": "HSC Physics", "fee": 1500},
            ip_address="192.168.1.10",
        )

        # 2. Student payment log (Matches Figma Row 2)
        self.log_payment = log_activity(
            actor=self.student_user,
            actor_role="student",
            category=ActivityLog.EventCategory.PAYMENT,
            title="Submitted a bKash payment",
            subtitle="Amount · ৳1,299",
            action="payment.submitted",
            resource="Payments",
            details={"trx_id": "BKASH12345", "amount": 1299},
            ip_address="192.168.1.11",
        )

        # 3. Teacher application log (Matches Figma Row 4)
        self.log_teacher = log_activity(
            actor=self.teacher_user,
            actor_role="teacher",
            category=ActivityLog.EventCategory.USER,
            title="Applied to teach Biology",
            subtitle="Teacher application",
            action="teacher.applied",
            resource="Teacher",
            details={"subject": "Biology"},
        )

        # 4. Super Admin log by logged in user (Matches Figma Row 5: 'You')
        self.log_admin = log_activity(
            actor=self.admin_user,
            actor_role="super_admin",
            category=ActivityLog.EventCategory.CONTENT,
            title="Published HSC Chemistry",
            subtitle="Organic",
            action="course.published",
            resource="Courses",
        )

    def test_monitor_activity_logs_endpoint(self):
        response = self.client.get("/api/teacher/monitor/activity-logs/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        data = response.data["data"]
        self.assertGreaterEqual(len(data), 4)

        # Find the admin's own log and verify actor_name returns 'You'
        admin_row = next((item for item in data if item["id"] == self.log_admin.id), None)
        self.assertIsNotNone(admin_row)
        self.assertEqual(admin_row["actor_name"], "You")
        self.assertEqual(admin_row["actor_role_display"], "Super Admin")
        self.assertEqual(admin_row["title"], "Published HSC Chemistry")
        self.assertEqual(admin_row["subtitle"], "Organic")
        self.assertEqual(admin_row["relative_day"], "Today")
        self.assertIn(",", admin_row["formatted_date_time"])

    def test_activity_logs_filtering_by_role(self):
        # Filter by student role
        response = self.client.get("/api/teacher/monitor/activity-logs/?role=student")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data["data"]
        self.assertEqual(len(data), 2)
        for row in data:
            self.assertEqual(row["actor_role"], "student")

        # Filter by teacher role
        response_teacher = self.client.get("/api/teacher/monitor/activity-logs/?role=teacher")
        self.assertEqual(response_teacher.status_code, status.HTTP_200_OK)
        data_teacher = response_teacher.data["data"]
        self.assertEqual(len(data_teacher), 1)
        self.assertEqual(data_teacher[0]["title"], "Applied to teach Biology")

    def test_activity_logs_filtering_by_category_and_date(self):
        # Category filter
        response = self.client.get("/api/teacher/monitor/activity-logs/?category=payment")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["title"], "Submitted a bKash payment")

        # Date filter
        today_str = timezone.localdate().isoformat()
        response_date = self.client.get(f"/api/teacher/monitor/activity-logs/?date={today_str}")
        self.assertEqual(response_date.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response_date.data["data"]), 4)

    def test_activity_logs_search(self):
        # Search by phone number
        response = self.client.get("/api/teacher/monitor/activity-logs/?search=01811113333")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["data"]), 1)
        self.assertEqual(response.data["data"][0]["title"], "Applied to teach Biology")

        # Search by title
        response_title = self.client.get("/api/teacher/monitor/activity-logs/?search=bKash")
        self.assertEqual(response_title.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response_title.data["data"]), 1)

        # Search by log ID in search query
        response_log_id = self.client.get(f"/api/teacher/monitor/activity-logs/?search={self.log_payment.id}")
        self.assertEqual(response_log_id.status_code, status.HTTP_200_OK)
        matched_ids = [row["id"] for row in response_log_id.data["data"]]
        self.assertIn(self.log_payment.id, matched_ids)

        # Search by actor / user ID in actor_id query param
        response_actor = self.client.get(f"/api/teacher/monitor/activity-logs/?actor_id={self.teacher_user.id}")
        self.assertEqual(response_actor.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response_actor.data["data"]), 1)
        self.assertEqual(response_actor.data["data"][0]["id"], self.log_teacher.id)

        # Search by specific log id query param
        response_by_id = self.client.get(f"/api/teacher/monitor/activity-logs/?id={self.log_enroll.id}")
        self.assertEqual(response_by_id.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response_by_id.data["data"]), 1)
        self.assertEqual(response_by_id.data["data"][0]["id"], self.log_enroll.id)

    def test_activity_stats_endpoint(self):
        response = self.client.get("/api/teacher/monitor/activity-logs/stats/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        stats = response.data["data"]

        # Check 4 KPI cards matching Figma
        self.assertIn("today_activities", stats)
        self.assertIn("active_users", stats)
        self.assertIn("lessons_watched", stats)
        self.assertIn("monthly_signups", stats)

        self.assertGreaterEqual(stats["today_activities"]["value"], 4)
        self.assertEqual(stats["today_activities"]["label"], "Today's Activities")

    def test_activity_detail_endpoint(self):
        response = self.client.get(f"/api/teacher/monitor/activity-logs/{self.log_payment.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        item = response.data["data"]
        self.assertEqual(item["id"], self.log_payment.id)
        self.assertEqual(item["title"], "Submitted a bKash payment")
        self.assertEqual(item["subtitle"], "Amount · ৳1,299")
        self.assertEqual(item["details"]["trx_id"], "BKASH12345")
        self.assertEqual(item["ip_address"], "192.168.1.11")


