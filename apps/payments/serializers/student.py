from rest_framework import serializers

from apps.payments.models import PaymentSubmission


class StudentPaymentSubmissionSerializer(serializers.ModelSerializer):
    course_id = serializers.IntegerField(read_only=True)
    course_name = serializers.SerializerMethodField()
    course_slug = serializers.SerializerMethodField()
    bundle_id = serializers.IntegerField(read_only=True)
    bundle_name = serializers.SerializerMethodField()
    bundle_slug = serializers.SerializerMethodField()
    type = serializers.SerializerMethodField()

    def get_course_name(self, obj):
        return obj.course.name if obj.course_id else None

    def get_course_slug(self, obj):
        return obj.course.slug if obj.course_id else None

    def get_bundle_name(self, obj):
        return obj.bundle.name if obj.bundle_id else None

    def get_bundle_slug(self, obj):
        return obj.bundle.slug if obj.bundle_id else None

    def get_type(self, obj):
        return "bundle" if obj.bundle_id else "course"

    class Meta:
        model = PaymentSubmission
        fields = (
            "id",
            "course_id",
            "course_name",
            "course_slug",
            "bundle_id",
            "bundle_name",
            "bundle_slug",
            "type",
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
            "bundle_id",
            "bundle_name",
            "bundle_slug",
            "type",
            "status",
            "rejection_reason",
            "submitted_at",
            "updated_at",
        )


class StudentPaymentSubmissionCreateSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=("course", "bundle"), default="course")
    transaction_id = serializers.RegexField(
        regex=r"^[A-Za-z0-9]{8,30}$",
        error_messages={"invalid": "Invalid transaction ID format. Must be 8-30 alphanumeric characters."},
    )
    bkash_phone_number = serializers.RegexField(
        regex=r"^01[3-9]\d{8}$",
        error_messages={"invalid": "Invalid phone number. Must be a valid Bangladesh mobile number (01XXXXXXXXX)."},
    )
    payment_method = serializers.CharField(required=False, allow_blank=True, default="other")
    note = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_payment_method(self, value):
        cleaned = (value or "").strip().lower()
        return cleaned or "other"
