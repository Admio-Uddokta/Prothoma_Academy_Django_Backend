from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.models import User, UserRole, UserStreak
from apps.notifications.models import Notification
from apps.student_dashboard.models import PointTransaction, StudentProfile
from apps.student_dashboard.services.learning import (
    award_daily_login_points,
    record_learning_activity,
)


class DailyLoginPointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="daily-login@example.com",
            password="test-password",
            role=UserRole.STUDENT,
            is_active=True,
        )

    def test_daily_reward_is_awarded_only_once_per_day(self):
        first = award_daily_login_points(self.user)
        second = award_daily_login_points(self.user)

        self.assertEqual(first["daily_points"], 2)
        self.assertEqual(second["daily_points"], 0)
        self.assertEqual(
            PointTransaction.objects.filter(
                user=self.user,
                activity_type=PointTransaction.ActivityType.DAILY_LOGIN,
            ).count(),
            1,
        )
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 1)

    def test_seven_day_login_milestone_awards_bonus(self):
        UserStreak.objects.update_or_create(
            user=self.user,
            defaults={
                "last_login_date": timezone.localdate() - timedelta(days=1),
                "current_login_streak_days": 6,
                "longest_login_streak_days": 6,
            },
        )

        rewards = award_daily_login_points(self.user)

        self.assertEqual(rewards["daily_points"], 2)
        self.assertEqual(rewards["bonus_points"], 5)
        self.assertEqual(
            PointTransaction.objects.filter(
                user=self.user,
                activity_type=PointTransaction.ActivityType.LOGIN_STREAK_BONUS,
            ).count(),
            1,
        )

    def test_seven_missed_days_does_not_deduct_without_sufficient_points(self):
        UserStreak.objects.update_or_create(
            user=self.user,
            defaults={
                "last_login_date": timezone.localdate() - timedelta(days=8),
                "current_login_streak_days": 4,
                "longest_login_streak_days": 4,
            },
        )

        rewards = award_daily_login_points(self.user)

        self.assertEqual(rewards["penalty_points"], 0)
        self.assertFalse(
            PointTransaction.objects.filter(
                user=self.user,
                activity_type=PointTransaction.ActivityType.LOGIN_STREAK_PENALTY,
            ).exists()
        )

    def test_learning_points_create_one_notification(self):
        record_learning_activity(
            self.user,
            mcqs_attempted=1,
            activity_type=PointTransaction.ActivityType.MCQ_ATTEMPTED,
            source_key="test-mcq-attempt",
        )
        record_learning_activity(
            self.user,
            mcqs_attempted=1,
            activity_type=PointTransaction.ActivityType.MCQ_ATTEMPTED,
            source_key="test-mcq-attempt",
        )

        transaction = PointTransaction.objects.get(
            user=self.user,
            source_key="test-mcq-attempt",
        )
        self.assertEqual(transaction.points, 10)
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 1)


class StudentDashboardViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="dashboard@example.com",
            password="test-password",
            full_name="Dashboard Student",
            role=UserRole.STUDENT,
            is_active=True,
        )
        StudentProfile.objects.create(user=self.user, full_name="Dashboard Student")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_dashboard_returns_only_dashboard_data(self):
        response = self.client.get("/api/student/dashboard/")

        self.assertEqual(response.status_code, 200)
        data = response.data["data"]
        self.assertEqual(
            data["student"],
            {"name": "Dashboard Student", "profile_picture_url": None},
        )
        self.assertEqual(
            set(data),
            {
                "student",
                "summary",
                "streak",
                "weekly_report",
                "leaderboard",
                "continue_learning",
                "courses",
            },
        )
        self.assertEqual(data["courses"], [])
        self.assertIsNone(data["continue_learning"])
        self.assertEqual(
            data["summary"],
            {
                "enrolled_courses_count": 0,
                "pending_courses_count": 0,
                "completed_courses_count": 0,
                "average_score": 0,
                "total_points": 0,
                "rank": 1,
            },
        )
        self.assertEqual(data["streak"]["current_days"], 0)
        self.assertEqual(data["streak"]["longest_days"], 0)
        self.assertEqual(len(data["streak"]["days"]), 7)
        self.assertEqual(len(data["weekly_report"]["days"]), 7)
        self.assertIn("day_name", data["weekly_report"]["days"][0])
        self.assertNotIn("date", data["weekly_report"]["days"][0])
        self.assertEqual(data["weekly_report"]["days"][0]["points_earned"], 0)
        self.assertEqual(
            data["leaderboard"]["entries"],
            [
                {
                    "rank": 1,
                    "name": "Dashboard Student",
                    "points": 0,
                    "is_current_user": True,
                }
            ],
        )
