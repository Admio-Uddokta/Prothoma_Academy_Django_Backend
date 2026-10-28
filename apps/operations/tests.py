from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole


class OperationsEndpointsTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin_user = User.objects.create_user(
            email="operations_admin@prothoma.com",
            phone_number="01799990002",
            password="Password123!",
            role=UserRole.SUPER_ADMIN,
            is_staff=True,
            is_superuser=True,
            is_active=True,
        )
        self.client.force_authenticate(user=self.admin_user)

    def test_operations_payments_endpoint(self):
        response = self.client.get("/api/operations/payments/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)

    def test_operations_approvals_endpoint(self):
        response = self.client.get("/api/operations/approvals/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)

    def test_operations_enrollments_endpoint(self):
        response = self.client.get("/api/operations/enrollments/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
