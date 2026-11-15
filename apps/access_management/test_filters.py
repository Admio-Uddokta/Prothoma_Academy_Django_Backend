from datetime import timedelta
from django.test import TestCase
from django.utils import timezone

from apps.access_management.common import (
    filter_by_date_range,
    filter_by_exact,
    filter_by_int_id,
)
from apps.monitor.models import ActivityLog


class QueryFilteringHelperTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.log1 = ActivityLog.objects.create(
            category="payment",
            action="submit",
            title="Payment 1",
        )
        self.log2 = ActivityLog.objects.create(
            category="system",
            action="login",
            title="Login 1",
        )

    def test_filter_by_exact(self):
        qs = ActivityLog.objects.all()
        filtered = filter_by_exact(qs, {"category": "payment"}, "category", "category")
        self.assertEqual(filtered.count(), 1)
        self.assertEqual(filtered.first().id, self.log1.id)

    def test_filter_by_exact_case_insensitive(self):
        qs = ActivityLog.objects.all()
        filtered = filter_by_exact(qs, {"category": "PAYMENT"}, "category", "category")
        self.assertEqual(filtered.count(), 1)

    def test_filter_by_exact_ignores_all_or_empty(self):
        qs = ActivityLog.objects.all()
        filtered = filter_by_exact(qs, {"category": "all"}, "category", "category")
        self.assertEqual(filtered.count(), 2)
        filtered_empty = filter_by_exact(qs, {"category": ""}, "category", "category")
        self.assertEqual(filtered_empty.count(), 2)

    def test_filter_by_int_id(self):
        qs = ActivityLog.objects.all()
        filtered = filter_by_int_id(qs, {"id": str(self.log1.id)}, ("id", "log_id"), "id")
        self.assertEqual(filtered.count(), 1)
        self.assertEqual(filtered.first().id, self.log1.id)

    def test_filter_by_int_id_ignores_non_digit(self):
        qs = ActivityLog.objects.all()
        filtered = filter_by_int_id(qs, {"id": "invalid_abc"}, ("id", "log_id"), "id")
        self.assertEqual(filtered.count(), 2)

    def test_filter_by_date_range(self):
        qs = ActivityLog.objects.all()
        today_str = self.now.strftime("%Y-%m-%d")
        filtered = filter_by_date_range(qs, {"date": today_str}, "created_at")
        self.assertEqual(filtered.count(), 2)

        future_str = (self.now + timedelta(days=2)).strftime("%Y-%m-%d")
        filtered_future = filter_by_date_range(qs, {"date": future_str}, "created_at")
        self.assertEqual(filtered_future.count(), 0)
