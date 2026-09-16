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
    CourseMCQ,
    CourseMCQQuestion,
    CourseCertificate,
    MCQAttempt,
    CourseEnrollment,
)
# ---------------------------------------------------------------------------
# Course / content serializers
# ---------------------------------------------------------------------------
class CategorySimpleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name", "slug")


class SubcategorySimpleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subcategory
        fields = ("id", "name", "slug")


class CourseListSerializer(serializers.ModelSerializer):
    category = serializers.SerializerMethodField(read_only=True)
    subcategory = SubcategorySimpleSerializer(read_only=True)
    cover_image_url = serializers.SerializerMethodField(read_only=True)
    is_free = serializers.BooleanField(read_only=True)
    modules_count = serializers.SerializerMethodField(read_only=True)
    is_enrolled = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Course
        fields = (
            "id",
            "name",
            "slug",
            "description",
            "cover_image_url",
            "price",
            "is_free",
            "enrollment_count",
            "is_published",
            "modules_count",
            "category",
            "subcategory",
            "is_enrolled",
        )

    def get_category(self, obj):
        subcategory = getattr(obj, "subcategory", None)
        category = getattr(subcategory, "category", None) if subcategory else None
        if not category:
            return None
        return {
            "id": category.id,
            "name": category.name,
            "slug": category.slug,
        }

    def get_modules_count(self, obj):
        try:
            return obj.modules.count()
        except Exception:
            return 0

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return None
        request = self.context.get("request")
        url = obj.cover_image.url
        if request is not None:
            return request.build_absolute_uri(url)
        return url

    def get_is_enrolled(self, obj):
        enrolled_ids = self.context.get("enrolled_ids") or set()
        return obj.id in enrolled_ids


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
class QuizQuestionPublicSerializer(serializers.ModelSerializer):
    explanation_image = (
        serializers.SerializerMethodField()
    )

    class Meta:
        model = CourseMCQQuestion
        fields = (
            "id",
            "question",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "order",
            "explanation",
            "explanation_image",
            "explanation_note",
            "explanation_video_url",
        )

    def get_explanation_image(self, obj):
        request = self.context.get("request")
        if obj.explanation_image and request:
            return request.build_absolute_uri(obj.explanation_image.url)
        return None


class QuizPublicSerializer(serializers.ModelSerializer):
    questions = QuizQuestionPublicSerializer(many=True, read_only=True)
    lesson_title = serializers.CharField(source="lesson.title", read_only=True, default=None)
    module_title = serializers.CharField(source="module.title", read_only=True, default=None)
    course_title = serializers.SerializerMethodField()
    question_count = serializers.IntegerField(
        source="questions.count", read_only=True, default=0
    )

    class Meta:
        model = CourseMCQ
        fields = (
            "id",
            "title",
            "pass_score",
            "order",
            "is_active",
            "lesson_title",
            "module_title",
            "course_title",
            "question_count",
            "questions",
            "duration_minutes",
            "is_duration_enabled",
        )

    def get_course_title(self, obj):
        course = None
        if obj.lesson_id:
            lesson = getattr(obj, "lesson", None)
            module = getattr(lesson, "module", None) if lesson else None
            course = getattr(module, "course", None) if module else None
        elif obj.module_id:
            module = getattr(obj, "module", None)
            course = getattr(module, "course", None) if module else None

        if course is None:
            return None
        return getattr(course, "name", None) or getattr(course, "title", None)


from apps.content.models import CourseCQ, CourseCQQuestion, CQAttempt, CQAttemptAttachment, CQQuestionAnswer

class StudentCQAttemptAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = CQAttemptAttachment
        fields = ['id', 'question', 'file', 'uploaded_at']

class StudentCourseCQQuestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseCQQuestion
        fields = ['id', 'question', 'order', 'image']

class StudentCourseCQSerializer(serializers.ModelSerializer):
    questions = StudentCourseCQQuestionSerializer(many=True, read_only=True)
    
    class Meta:
        model = CourseCQ
        fields = ['id', 'title', 'header_text', 'order', 'questions', 'duration_minutes', 'is_duration_enabled']

class StudentCQQuestionAnswerSerializer(serializers.ModelSerializer):
    class Meta:
        model = CQQuestionAnswer
        fields = ['id', 'question', 'user', 'submitted_answer']

class StudentCQAttemptSerializer(serializers.ModelSerializer):
    answers = StudentCQQuestionAnswerSerializer(many=True, read_only=True)
    attachments = StudentCQAttemptAttachmentSerializer(many=True, read_only=True)
    
    class Meta:
        model = CQAttempt
        fields = ['id', 'cq', 'score', 'feedback', 'status', 'submitted_at', 'answers', 'attachments']
        read_only_fields = ['score', 'feedback', 'status', 'submitted_at']

class StudentMCQAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = MCQAttempt
        fields = ['id', 'mcq', 'score', 'submitted_at']
        read_only_fields = ['score', 'submitted_at']
