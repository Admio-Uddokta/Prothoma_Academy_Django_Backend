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


class StudentPaymentSubmissionUpdateSerializer(serializers.ModelSerializer):
    transaction_id = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)
    bkash_phone_number = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)
    note = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)
    payment_method = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)

    class Meta:
        model = PaymentSubmission
        fields = ("transaction_id", "bkash_phone_number", "note", "payment_method")

    def validate_transaction_id(self, value):
        if not value:
            raise serializers.ValidationError("Please provide a transaction ID.")
        return value

    def validate_bkash_phone_number(self, value):
        if not value:
            raise serializers.ValidationError("Please provide your Bkash number.")
        return value

    def update(self, instance, validated_data):
        # Keep the endpoint's existing behavior: omitting ``note`` clears it,
        # while an empty or omitted payment method leaves the current value.
        instance.note = validated_data.get("note", "")
        payment_method = validated_data.get("payment_method")
        if payment_method:
            instance.payment_method = payment_method
        instance.transaction_id = validated_data["transaction_id"]
        instance.bkash_phone_number = validated_data["bkash_phone_number"]
        instance.save(
            update_fields=[
                "transaction_id",
                "bkash_phone_number",
                "note",
                "payment_method",
                "updated_at",
            ]
        )
        return instance
