from rest_framework import serializers

from apps.reviews.models import Review

class ReviewListSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = (
            "id",
            "name",
            "institute",
            "academic_class",
            "academic_group",
            "review",
            "video_url",
            "image",
            "image_url",
            "is_published",
            "role",
            "created_at",
        )
        read_only_fields = ("id", "image_url", "created_at")

    def get_image_url(self, obj):
        if not obj.image:
            return ""
        request = self.context.get("request")
        return request.build_absolute_uri(obj.image.url) if request else obj.image.url
