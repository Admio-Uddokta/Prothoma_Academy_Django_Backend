from rest_framework import serializers

from apps.payments.models import PaymentSubmission


class StudentPaymentSubmissionSerializer(serializers.ModelSerializer):
    course_id = serializers.IntegerField(read_only=True)
    course_name = serializers.CharField(source="course.name", read_only=True)
    course_slug = serializers.CharField(source="course.slug", read_only=True)

    class Meta:
        model = PaymentSubmission
        fields = (
            "id",
            "course_id",
            "course_name",
            "course_slug",
            "payment_method",
            "transaction_id",
            "bkash_phone_number",
            "note",
            "status",
            "amount",
            "rejection_reason",
            "submitted_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "course_id",
            "course_name",
            "course_slug",
            "status",
            "rejection_reason",
            "submitted_at",
            "updated_at",
        )
