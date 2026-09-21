from rest_framework import serializers

from apps.quizzes.models import (
    CQAttempt,
    CQAttemptAttachment,
    CQQuestionAnswer,
    CourseCQ,
    CourseCQQuestion,
    CourseMCQ,
    CourseMCQQuestion,
    MCQAttempt,
)


class QuizQuestionPublicSerializer(serializers.ModelSerializer):
    explanation_image = serializers.SerializerMethodField()

    class Meta:
        model = CourseMCQQuestion
        fields = (
            "id", "question", "option_a", "option_b", "option_c", "option_d",
            "order", "explanation", "explanation_image", "explanation_note",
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
    question_count = serializers.IntegerField(source="questions.count", read_only=True, default=0)

    class Meta:
        model = CourseMCQ
        fields = (
            "id", "title", "pass_score", "order", "is_active", "lesson_title",
            "module_title", "course_title", "question_count", "questions",
            "duration_minutes", "is_duration_enabled",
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
        return getattr(course, "name", None) or getattr(course, "title", None) if course else None


class StudentCQAttemptAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = CQAttemptAttachment
        fields = ["id", "question", "file", "uploaded_at"]


class StudentCourseCQQuestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseCQQuestion
        fields = ["id", "question", "order", "image"]


class StudentCourseCQSerializer(serializers.ModelSerializer):
    questions = StudentCourseCQQuestionSerializer(many=True, read_only=True)

    class Meta:
        model = CourseCQ
        fields = ["id", "title", "header_text", "order", "questions", "duration_minutes", "is_duration_enabled"]


class StudentCQQuestionAnswerSerializer(serializers.ModelSerializer):
    class Meta:
        model = CQQuestionAnswer
        fields = ["id", "question", "user", "submitted_answer"]


class StudentCQAttemptSerializer(serializers.ModelSerializer):
    answers = StudentCQQuestionAnswerSerializer(many=True, read_only=True)
    attachments = StudentCQAttemptAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = CQAttempt
        fields = ["id", "cq", "score", "feedback", "status", "is_retake", "submitted_at", "answers", "attachments"]
        read_only_fields = ["score", "feedback", "status", "submitted_at"]


class StudentMCQAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = MCQAttempt
        fields = ["id", "mcq", "score", "is_retake", "submitted_at"]
        read_only_fields = ["score", "submitted_at"]
