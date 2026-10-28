from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole
from apps.access_management.models import AdminActivityLog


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

        AdminActivityLog.objects.create(
            actor=self.admin_user,
            action="test.action",
            resource="Activity Log",
            description="Testing monitor log endpoint.",
        )

    def test_monitor_activity_logs_endpoint(self):
        response = self.client.get("/api/monitor/activity-logs/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        self.assertTrue(len(response.data["data"]) >= 1)
