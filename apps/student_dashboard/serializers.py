from rest_framework import serializers

from apps.lessons.models import Lesson, LessonResource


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


def serialize_course_card(course, progress=None, request=None):
    from apps.student_dashboard.models import ProgressStatus
    cover_image_url = None
    if course.cover_image and request is not None:
        cover_image_url = request.build_absolute_uri(course.cover_image.url)
    return {
        "id": course.id,
        "name": course.name,
        "slug": course.slug,
        "cover_image_url": cover_image_url,
        "progress_percent": progress.progress_percent if progress else 0,
        "status": progress.status if progress else ProgressStatus.NOT_STARTED,
        "last_accessed_at": progress.last_accessed_at if progress else None,
    }


course_card = serialize_course_card


