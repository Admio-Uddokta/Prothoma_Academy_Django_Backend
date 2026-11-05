from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole
from apps.notifications.models import Announcement, Notification, NotificationCategory, TargetAudience
from apps.notifications.services import (
    broadcast_announcement,
    create_announcement_and_broadcast,
    create_bulk_notifications,
    create_notification,
    notify_admins,
    notify_role,
)


class NotificationServicesAndViewsTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Users
        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="Password123!",
            is_active=True,
            is_staff=True,
            role=UserRole.ADMIN,
        )
        self.teacher = User.objects.create_user(
            email="teacher@example.com",
            password="Password123!",
            is_active=True,
            role=UserRole.TEACHER,
        )
        self.student1 = User.objects.create_user(
            email="student1@example.com",
            password="Password123!",
            is_active=True,
            role=UserRole.STUDENT,
        )
        self.student2 = User.objects.create_user(
            email="student2@example.com",
            password="Password123!",
            is_active=True,
            role=UserRole.STUDENT,
        )

    def test_create_notification_helper(self):
        notif = create_notification(
            user=self.student1,
            title="Enrollment confirmed",
            message="Your payment is confirmed. Start your first lesson from the dashboard.",
            category=NotificationCategory.PAYMENT,
            notification_type="payment",
        )
        self.assertIsNotNone(notif.pk)
        self.assertEqual(notif.user, self.student1)
        self.assertEqual(notif.title, "Enrollment confirmed")
        self.assertEqual(notif.category, NotificationCategory.PAYMENT)
        self.assertFalse(notif.is_read)

    def test_create_bulk_notifications(self):
        users = [self.student1, self.student2]
        count = create_bulk_notifications(
            users=users,
            title="Class starting soon",
            message="Your live class begins in 30 minutes.",
            category=NotificationCategory.SYSTEM,
        )
        self.assertEqual(count, 2)
        self.assertEqual(Notification.objects.filter(category=NotificationCategory.SYSTEM).count(), 2)

    def test_notify_role_and_notify_admins(self):
        count_students = notify_role(
            role=UserRole.STUDENT,
            title="New lesson available",
            message="Check out the new video lesson.",
            category=NotificationCategory.COURSE,
        )
        self.assertEqual(count_students, 2)

        count_admins = notify_admins(
            title="New payment submitted",
            message="Student submitted a payment for review.",
            category=NotificationCategory.PAYMENT,
        )
        self.assertEqual(count_admins, 1)

    def test_create_announcement_and_broadcast(self):
        announcement, count = create_announcement_and_broadcast(
            created_by=self.admin,
            send_to=TargetAudience.STUDENTS,
            category=NotificationCategory.ACADEMIC,
            title="Midterm Exam Schedule",
            description="The exam will take place on Sunday at 10 AM.",
        )
        self.assertEqual(count, 2)  # only student1 and student2
        self.assertEqual(announcement.title, "Midterm Exam Schedule")
        self.assertEqual(Notification.objects.filter(announcement=announcement).count(), 2)

    def test_admin_notification_list_api(self):
        # Create notifications for admin: 1 payment, 1 announcement, 1 system (read)
        create_notification(
            user=self.admin,
            title="Payment Pending",
            message="Please verify bank transfer",
            category=NotificationCategory.PAYMENT,
        )
        ann, _ = create_announcement_and_broadcast(
            created_by=self.admin,
            send_to=TargetAudience.ALL,
            category=NotificationCategory.ANNOUNCEMENT,
            title="System Maintenance",
            description="Downtime expected tonight at 2 AM.",
        )
        read_notif = create_notification(
            user=self.admin,
            title="Welcome Admin",
            message="Dashboard initialized",
            category=NotificationCategory.SYSTEM,
        )
        read_notif.is_read = True
        read_notif.save()

        self.client.force_authenticate(user=self.admin)

        # GET all notifications via unified endpoint /api/notifications/
        res = self.client.get("/api/teacher/notifications/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        body = res.json()
        self.assertIn("counts", body)
        self.assertEqual(body["counts"]["all"], 3)
        self.assertEqual(body["counts"]["announcement"], 1)
        self.assertEqual(body["counts"]["unread"], 2)

        # Filter by Tab 'announcement'
        res_ann = self.client.get("/api/teacher/notifications/?tab=announcement")
        self.assertEqual(res_ann.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_ann.json()["data"]), 1)

        # Filter by Tab 'unread'
        res_unread = self.client.get("/api/teacher/notifications/?tab=unread")
        self.assertEqual(res_unread.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_unread.json()["data"]), 2)

        # Filter by Category 'payment'
        res_cat = self.client.get("/api/teacher/notifications/?category=payment")
        self.assertEqual(res_cat.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_cat.json()["data"]), 1)

        # Also test teacher using the exact same unified endpoint /api/notifications/
        create_notification(
            user=self.teacher,
            title="CQ Attempt Submitted",
            message="Student submitted CQ for grading",
            category=NotificationCategory.ASSESSMENT,
        )
        self.client.force_authenticate(user=self.teacher)
        res_teacher = self.client.get("/api/teacher/notifications/")
        self.assertEqual(res_teacher.status_code, status.HTTP_200_OK)
        teacher_body = res_teacher.json()
        # Teacher received the broadcast announcement (since send_to="all") + CQ attempt = 2 notifications
        self.assertEqual(teacher_body["counts"]["all"], 2)
        self.assertEqual(teacher_body["data"][0]["title"], "CQ Attempt Submitted")

    def test_announcement_create_api(self):
        self.client.force_authenticate(user=self.admin)
        payload = {
            "send_to": "students",
            "category": "academic",
            "title": "HSC 27 Biology Class",
            "description": "Please prepare chapter 4 before class.",
        }
        res = self.client.post("/api/teacher/notifications/announcements/", data=payload)
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.json()["notified_count"], 2)

        # Non-admin / student shouldn't be allowed to create announcement
        self.client.force_authenticate(user=self.student1)
        res_fail = self.client.post("/api/teacher/notifications/announcements/", data=payload)
        self.assertEqual(res_fail.status_code, status.HTTP_403_FORBIDDEN)

