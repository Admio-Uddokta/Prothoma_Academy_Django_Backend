from datetime import timedelta
from django.test import TestCase
from django.utils import timezone

from rest_framework import serializers

from apps.access_management.common import (
    filter_by_date_range,
    filter_by_exact,
    filter_by_int_id,
    get_object_or_404_response,
    save_serializer_or_400,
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

    def test_get_object_or_404_response_found(self):
        qs = ActivityLog.objects.all()
        obj, err = get_object_or_404_response(qs, "Log not found.", id=self.log1.id)
        self.assertIsNone(err)
        self.assertEqual(obj.id, self.log1.id)

    def test_get_object_or_404_response_not_found(self):
        qs = ActivityLog.objects.all()
        obj, err = get_object_or_404_response(qs, "Log not found.", id=999999)
        self.assertIsNone(obj)
        self.assertIsNotNone(err)
        self.assertEqual(err.status_code, 404)
        self.assertEqual(err.data.get("message"), "Log not found.")

    def test_get_object_or_404_response_with_api_response(self):
        qs = ActivityLog.objects.all()
        obj, err = get_object_or_404_response(qs, "Log not found.", use_api_response=True, id=999999)
        self.assertIsNone(obj)
        self.assertIsNotNone(err)
        self.assertEqual(err.status_code, 404)
        self.assertEqual(err.data.get("message"), "Log not found.")
        self.assertFalse(err.data.get("status"))

    def test_save_serializer_or_400_valid(self):
        class DummySerializer(serializers.Serializer):
            name = serializers.CharField()
            def create(self, validated_data):
                return validated_data

        serializer = DummySerializer(data={"name": "Test Item"})
        res = save_serializer_or_400(serializer, "Item saved successfully", status_code=201)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data.get("message"), "Item saved successfully")
        self.assertEqual(res.data.get("data", {}).get("name"), "Test Item")

    def test_save_serializer_or_400_invalid(self):
        class DummySerializer(serializers.Serializer):
            name = serializers.CharField()

        serializer = DummySerializer(data={})
        res = save_serializer_or_400(serializer, "Item saved successfully")
        self.assertEqual(res.status_code, 400)
        self.assertIn("name", res.data)
