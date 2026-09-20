from django.db import transaction
from django.utils.text import slugify
from rest_framework import serializers

from apps.content.models import (
    Category,
    Course,
    Lesson,
    LessonResource,
    LessonResourceType,
    Module,
    Subcategory,
    CourseCertificate,
    CourseEnrollment,
)

# ---------------------------------------------------------------------------
# Course / content serializers - now imported from apps.courses.serializers
# ---------------------------------------------------------------------------
from apps.courses.serializers import (
    CategorySimpleSerializer,
    SubcategorySimpleSerializer,
    CourseListSerializer,
    CertificateSerializer,
    StudentBundleSerializer,
)


class LessonResourceSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    youtube_embed_url = serializers.SerializerMethodField()

    class Meta:
        model = LessonResource
        fields = (
            "id",
            "title",
            "slug",
            "content_type",
            "order",
            "is_preview",
            "is_published",
            "text_content",
            "file_url",
            "youtube_url",
            "youtube_embed_url",
            "external_url",
            "embed_url",
            "duration_seconds",
            "created_at",
        )

    def get_file_url(self, obj):
        if not obj.file:
            return ""
        request = self.context.get("request")
        url = obj.file.url
        if request is not None:
            return request.build_absolute_uri(url)
        return url

    def get_youtube_embed_url(self, obj):
        return obj.get_youtube_embed_url()


class LessonSimpleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lesson
        fields = ("id", "title", "slug", "is_preview", "is_published")


class CertificateSerializer(serializers.ModelSerializer):
    course_name = serializers.CharField(source="course.name", read_only=True)
    issued_at = serializers.DateTimeField(read_only=True)

    class Meta:
        model = CourseCertificate
        fields = ("id", "course", "course_name", "certificate_code", "issued_at")


# ---------------------------------------------------------------------------
# MCQ serializers (student facing — correct answers never exposed)
# ---------------------------------------------------------------------------
