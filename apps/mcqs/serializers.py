from rest_framework import serializers

from apps.mcqs.models import (
    CQAttempt,
    CQQuestionAnswer,
    CourseCQ,
    CourseCQQuestion,
    CourseMCQ,
    CourseMCQQuestion,
    MCQAttempt,
)


class MCQQuestionPublicSerializer(serializers.ModelSerializer):
    explanation_image = serializers.SerializerMethodField()
    correct_option = serializers.SerializerMethodField()

    class Meta:
        model = CourseMCQQuestion
        fields = (
            "id", "question", "option_a", "option_b", "option_c", "option_d",
            "order", "explanation", "explanation_image", "explanation_note",
            "explanation_video_url", "correct_option",
        )

    def get_explanation_image(self, obj):
        request = self.context.get("request")
        if obj.explanation_image and request:
            return request.build_absolute_uri(obj.explanation_image.url)
        return None

    def get_correct_option(self, obj):
        """Return correct_option only when duration is disabled (no timed exam)."""
        if self.context.get("include_answers", False):
            return obj.correct_option
        return None


class MCQPublicSerializer(serializers.ModelSerializer):
    questions = serializers.SerializerMethodField()
    lesson_title = serializers.CharField(source="lesson.title", read_only=True, default=None)
    module_title = serializers.CharField(source="module.title", read_only=True, default=None)
    course_title = serializers.SerializerMethodField()
    question_count = serializers.IntegerField(source="questions.count", read_only=True, default=0)
    is_retake = serializers.SerializerMethodField()

    class Meta:
        model = CourseMCQ
        fields = (
            "id", "title", "pass_score", "order", "is_active", "lesson_title",
            "module_title", "course_title", "question_count", "questions",
            "duration_minutes", "is_duration_enabled", "is_retake",
        )

    def get_questions(self, obj):
        """Forward include_answers context based on is_duration_enabled."""
        include_answers = not obj.is_duration_enabled
        context = {**self.context, "include_answers": include_answers}
        return MCQQuestionPublicSerializer(
            obj.questions.all(), many=True, context=context
        ).data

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

    def get_is_retake(self, obj):
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            return MCQAttempt.objects.filter(user=request.user, mcq=obj).exists()
        return False


class StudentCourseCQQuestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseCQQuestion
        fields = ["id", "question", "order", "marks", "image"]


class StudentCourseCQSerializer(serializers.ModelSerializer):
    questions = StudentCourseCQQuestionSerializer(many=True, read_only=True)
    is_retake = serializers.SerializerMethodField()

    class Meta:
        model = CourseCQ
        fields = ["id", "title", "header_text", "order", "questions", "duration_minutes", "is_duration_enabled", "is_retake"]

    def get_is_retake(self, obj):
        request = self.context.get("request")
        if request and request.user and request.user.is_authenticated:
            return CQAttempt.objects.filter(user=request.user, cq=obj).exists()
        return False


class StudentCQQuestionAnswerSerializer(serializers.ModelSerializer):
    submitted_file = serializers.SerializerMethodField()

    class Meta:
        model = CQQuestionAnswer
        fields = ["id", "question", "submitted_text", "submitted_file", "marks_obtained"]

    def get_submitted_file(self, obj):
        request = self.context.get("request")
        if obj.submitted_file and request:
            return request.build_absolute_uri(obj.submitted_file.url)
        return None


class StudentCQAttemptSerializer(serializers.ModelSerializer):
    answers = StudentCQQuestionAnswerSerializer(many=True, read_only=True)

    class Meta:
        model = CQAttempt
        fields = ["id", "cq", "total_marks", "feedback", "status", "is_retake", "submitted_at", "answers"]
        read_only_fields = ["total_marks", "feedback", "status", "submitted_at"]


class StudentMCQAttemptSerializer(serializers.ModelSerializer):
    class Meta:
        model = MCQAttempt
        fields = ["id", "mcq", "score", "is_retake", "submitted_at"]
        read_only_fields = ["score", "submitted_at"]

